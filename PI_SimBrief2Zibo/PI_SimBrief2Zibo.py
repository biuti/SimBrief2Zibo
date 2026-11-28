"""
SimBrief2Zibo
X-Plane plugin

Fetches the latest OFP from SimBrief and creates the files Zibo B737-800 modified
and LevelUp B737NG Series need for the UPLINK and CO ROUTE features.

Copyright (c) 2025-2026, Antonio Golfari
All rights reserved.

This source code is licensed under the BSD-style license found in the
LICENSE file in the root directory of this source tree.
"""

import json
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from .scripts import __version__, create_command, log, xp
from .scripts.atis import AtisResult, DatisService, describe_stamp, fetch_atis
from .scripts.dref import Dref
from .scripts.simbrief import FlightInfo, OfpResult, SimBrief
from .scripts.widget import AtisWindow, DetailsWindow, wrap_lines

# XPPython3 required plugin parameters
NAME = 'SimBrief2Zibo'
SIG = 'xppython3.simbrief2zibo'
DESC = 'Fetches latest OFP Data from SimBrief and creates the file ZIBO B738 requires'
COMMAND_ORIGIN = 'simbrief2zibo'


class Aircraft(NamedTuple):
    name: str
    path_tag: str  # must be part of the aircraft path


AIRCRAFTS = (
    Aircraft('Zibo', 'B737-800X'),
    Aircraft('LevelUp', 'LevelUp'),
)

# Flight loop interval: positive numbers are seconds, 0 disabled, negative numbers are cycles
DEFAULT_SCHEDULE = 15
QUERY_SCHEDULE = 3  # while a SimBrief request is running

# atis.guru is the only D-ATIS service online (the others are kept in scripts/atis.py, see the comment there)
DATIS: DatisService | None = DatisService.GURU  # None: no D-ATIS widget

DETAILS_POS = (100, 400)
ATIS_POS = (100, 800)


class PythonInterface:
    """X-Plane plugin: flight loop state machine, menu, commands, widget handlers"""

    def __init__(self) -> None:
        self.name = f"{NAME} - v{__version__}"
        self.sig = SIG
        self.desc = DESC

        # folders
        xp_root = Path(xp.getSystemPath())
        prefs = Path(xp.getPrefsPath()).parent
        self.plans = prefs.parent / 'FMS plans'
        self.avitab = xp_root / 'Resources' / 'plugins' / 'AviTab'
        self.config_file = prefs / 'simbrief2zibo.prf'

        # settings
        self.pilot_id: int | None = None  # SimBrief UserID
        self.load_settings()

        # aircraft
        self.aircraft: str | None = None
        self.acf_path: str | None = None
        self.dref: Dref | None = None

        # workers: network calls never run on the X-Plane thread
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix=NAME)
        self.ofp_task: Future[OfpResult] | None = None
        self.datis_task: Future[AtisResult] | None = None

        # OFP
        self.request_id: str | None = None  # OFP generated ID
        self.refused_id: int | None = None  # pilot ID SimBrief refused: no new query until it changes
        self.flight: FlightInfo | None = None  # information to display in the details window
        self.details_message = ""  # text displayed in widget info_line

        # D-ATIS
        self.datis_request: tuple[str, str] | None = None  # (ICAO, section) waiting to be served
        self.datis_content: list[str] = []
        self.datis_message = ""

        # status flags
        self.flight_started = False  # tracks simulation phase
        self.fp_checked = False  # tracks app phase

        # windows
        self.details: DetailsWindow | None = None
        self.datis: AtisWindow | None = None

        self.loop_id = None
        self.loop_schedule: float = DEFAULT_SCHEDULE

        self.main_menu = self.create_main_menu()
        self.commands = self.create_commands()

    # ---- aircraft and simulator state -----------------------------------------------

    @property
    def aircraft_detected(self) -> bool:
        self.check_aircraft()
        return self.aircraft is not None

    @property
    def at_gate(self) -> bool:
        return bool(self.dref and self.dref.at_gate)

    def check_aircraft(self) -> None:
        _, acf_path = xp.getNthAircraftModel(0)
        if acf_path == self.acf_path:
            return
        self.acf_path = acf_path
        self.aircraft = next((a.name for a in AIRCRAFTS if a.path_tag in acf_path), None)
        if self.aircraft:
            log.debug("aircraft detected: %s", self.aircraft)
            if 'not detected' in self.details_message:
                self.details_message = f"{self.aircraft} detected"
            if self.dref is None:
                self.dref = Dref()
        else:
            log.debug("no useful aircraft detected")
            self.dref = None

    # ---- settings -------------------------------------------------------------------

    def load_settings(self) -> None:
        """Missing or corrupted file: no pilot ID yet, the widget asks for it"""
        try:
            data = json.loads(self.config_file.read_text(encoding='utf-8'))
            self.pilot_id = int(data['settings']['pilot_id'])
        except (OSError, ValueError, KeyError, TypeError):
            self.pilot_id = None

    def save_settings(self) -> None:
        user_id = xp.getWidgetDescriptor(self.details.pilot_id_input).strip()
        if not user_id.isdigit():
            # user gave something else in input
            self.details_message = "pilotID has to be a number"
            xp.setWidgetDescriptor(self.details.pilot_id_input, "")
            return
        try:
            self.config_file.write_text(json.dumps({'settings': {'pilot_id': int(user_id)}}), encoding='utf-8')
        except OSError as e:
            log.error("settings not saved: %s", e)
            self.details_message = "Error saving settings"
            return
        self.pilot_id = int(user_id)
        self.refused_id = None  # whatever the user saved, give it a chance
        self.details_message = 'settings saved'
        self.details.setup_widget(self.pilot_id)

    # ---- menu and commands ----------------------------------------------------------

    def create_main_menu(self):
        menu = xp.createMenu('SimBrief2Zibo', handler=self.menu_callback)
        xp.appendMenuItem(menu, 'OFP Details', 1)
        if DATIS:
            xp.appendMenuItem(menu, 'D-ATIS', 2)
        return menu

    def menu_callback(self, menu_ref, item) -> None:
        if item == 1:
            self.show_details()
        elif item == 2:
            self.show_datis()

    def create_commands(self) -> list:
        specs = [
            ('details_window_toggle', "Toggle SimBrief2Zibo OFP details window.", self.toggle_details),
            ('reload_simbrief_ofp', "Send a OFP request to SimBrief", self.reload_ofp),
        ]
        if DATIS:
            specs.append(('datis_window_toggle', "Toggle SimBrief2Zibo D-ATIS window.", self.toggle_datis))
        return [
            create_command(name=f"{COMMAND_ORIGIN}/{name}", description=description, callback=callback)
            for name, description, callback in specs
        ]

    def show_details(self) -> None:
        if self.details is None:
            self.details = DetailsWindow(*DETAILS_POS, self.pilot_id)
            xp.addWidgetCallback(self.details.widget, self.details_handler)
        else:
            self.details.set_window_visible()

    def show_datis(self) -> None:
        if self.datis is None:
            self.datis = AtisWindow(*ATIS_POS)
            xp.addWidgetCallback(self.datis.widget, self.datis_handler)
        else:
            self.datis.set_window_visible()

    def toggle_details(self, phase: int, duration: float) -> None:
        if phase > 0:
            return
        if self.details is None:
            self.show_details()
        else:
            self.details.toggle_window()

    def toggle_datis(self, phase: int, duration: float) -> None:
        if phase > 0:
            return
        if self.datis is None:
            self.show_datis()
        else:
            self.datis.toggle_window()

    def reload_ofp(self, phase: int, duration: float) -> None:
        if phase > 0:
            return
        if self.aircraft_detected and self.fp_checked:
            self.details_message = 'OFP reload requested'
            self.fp_checked = False

    # ---- widget handlers (called by X-Plane on every widget message) -------------------

    def details_handler(self, message, widget, param1, param2) -> int:
        w = self.details
        if w is None:
            return 1

        w.check_info_line(self.details_message)

        if self.aircraft_detected and self.fp_checked and self.flight:
            w.check_content_widget(self.flight.display_lines())
            w.show_content_widget()
        else:
            w.hide_content_widget()
        w.set_reload_visible(self.fp_checked and not self.flight_started)

        if message == xp.Message_CloseButtonPushed:
            w.hide_window()
            return 1

        if message == xp.Msg_PushButtonPressed:
            if param1 == w.popout_button:
                w.switch_window_position()
            elif param1 == w.save_button:
                self.save_settings()
            elif param1 == w.edit_button:
                xp.setWidgetDescriptor(w.pilot_id_input, f"{self.pilot_id}")
                self.pilot_id = None
                w.setup_widget()
            elif param1 == w.reload_button:
                self.fp_checked = False
                self.details_message = 'OFP reload requested'
            return 1
        return 0

    def datis_handler(self, message, widget, param1, param2) -> int:
        w = self.datis
        if w is None:
            return 0

        w.check_info_line(self.datis_message)

        if self.aircraft_detected and self.flight:
            w.check_descriptor(w.dep_button, self.flight.origin, show=True)
            w.check_descriptor(w.arr_button, self.flight.destination, show=True)
            if self.datis_content:
                w.check_content_widget(self.datis_content)
                w.show_content_widget()
            else:
                w.hide_content_widget()
            self.serve_datis_request()
        else:
            w.hide_content_widget()
            w.set_buttons_visible(False)

        if message == xp.Message_CloseButtonPushed:
            w.hide_window()
            return 1

        if message == xp.Msg_PushButtonPressed:
            if param1 == w.popout_button:
                w.switch_window_position()
            elif self.flight and param1 in (w.dep_button, w.arr_button):
                section = 'origin' if param1 == w.dep_button else 'destination'
                icao = self.flight.origin if section == 'origin' else self.flight.destination
                log.debug("ATIS request: %s, %s", icao, section)
                self.datis_request = (icao, section)
            return 1
        return 0

    # ---- D-ATIS ---------------------------------------------------------------------

    def serve_datis_request(self) -> None:
        """Collect a finished D-ATIS query, or start the one requested by the user"""
        if self.datis_task is not None:
            if not self.datis_task.done():
                return
            task, self.datis_task = self.datis_task, None
            try:
                self.show_datis_result(task.result())
            except Exception:
                self.datis_message = "An unknown error occurred"
                log.exception("unmanaged error in D-ATIS task")
            return

        if self.datis_request is None or DATIS is None:
            return
        icao, section = self.datis_request
        self.datis_request = None
        self.datis_content = []
        self.datis.clear_content_widget()
        self.datis_message = "Starting D-ATIS query ..."
        self.datis_task = self.executor.submit(fetch_atis, DATIS, icao, section)

    def show_datis_result(self, result: AtisResult) -> None:
        log.debug(
            "D-ATIS %s %s: %s, collected %s", result.icao, result.section,
            "no text" if result.text is None else f"{len(result.text)} chars", result.stamp
        )
        if result.error:
            self.datis_message = "Error retrieving D-ATIS"
            log.error("D-ATIS error for %s: %s", result.icao, result.error)
        elif result.text is None:
            # no D-ATIS available for the station
            self.datis_message = f"D-ATIS not available for {result.icao}"
        else:
            # the service keeps the last D-ATIS a user asked for: the info line must say how old it is
            status = describe_stamp(result.stamp) if result.stamp else ''
            self.datis_message = f"{result.icao} D-ATIS {status or f'{datetime.now(UTC):%H%M}Z'}:"
            self.datis_content = wrap_lines(result.text, self.datis.content_width)

    # ---- flight loop ----------------------------------------------------------------

    def loop_callback(self, last_call, elapsed, counter, ref_con) -> float:
        pilot_id = self.pilot_id
        log.debug(
            "loop: aircraft %s | in flight %s | pilot ID %s | FP checked %s | at gate %s | message: %s",
            self.aircraft_detected, self.flight_started, pilot_id, self.fp_checked, self.at_gate,
            self.details_message,
        )
        if self.aircraft_detected and pilot_id:
            if not self.flight_started:
                if not self.at_gate:
                    # engines started or airborne: stay quiet until the next turnaround
                    self.flight_started = True
                    self.ofp_task = None  # a late answer is of no use anymore
                    self.details_message = "Have a nice flight!"
                    self.loop_schedule = DEFAULT_SCHEDULE * 10
                elif not self.fp_checked and pilot_id != self.refused_id:
                    self.poll_ofp(pilot_id)
            elif self.at_gate:
                # look for a new OFP for a turnaround flight
                log.debug("flight end detected")
                self.flight_started = False
                self.fp_checked = False
                self.flight = None
                self.details_message = "Looking for a new OFP ..."
                self.loop_schedule = DEFAULT_SCHEDULE
        else:
            self.details_message = "Aircraft not detected" if not self.aircraft_detected else "SimBrief PilotID required"
            self.loop_schedule = DEFAULT_SCHEDULE * 5

        log.debug("loop done, schedule = %s sec", self.loop_schedule)
        return self.loop_schedule

    def poll_ofp(self, pilot_id: int) -> None:
        """Start the SimBrief query, then collect its answer on a later loop"""
        if self.ofp_task is None:
            self.details_message = "starting SimBrief query ..."
            self.ofp_task = self.executor.submit(SimBrief.run, pilot_id, self.plans, self.avitab, self.request_id)
            self.loop_schedule = QUERY_SCHEDULE
            return
        if not self.ofp_task.done():
            return  # no answer yet, waiting ...

        task, self.ofp_task = self.ofp_task, None
        self.loop_schedule = DEFAULT_SCHEDULE
        try:
            result = task.result()
        except Exception:
            self.details_message = "An unknown error occurred"
            log.exception("unmanaged error in SimBrief task")
            return

        self.details_message = result.message
        if result.refused:
            # wrong pilot ID: wait for the user to change it
            self.refused_id = pilot_id
            log.error("SimBrief refused pilot ID %s: %s", pilot_id, result.error)
        elif result.error:
            # a temporary error occurred (connection ...), the loop will try again
            log.error("SimBrief error: %s", result.error)
        elif result.flight:
            # we have a valid response
            self.request_id, self.flight = result.request_id, result.flight
            self.fp_checked = True
        elif self.flight:
            # reload was requested, no new OFP found: no need to keep checking right now
            self.fp_checked = True

    # ---- X-Plane lifecycle ----------------------------------------------------------

    def XPluginStart(self) -> tuple[str, str, str]:
        return self.name, self.sig, self.desc

    def XPluginEnable(self) -> int:
        xp.enableFeature("XPLM_USE_NATIVE_WIDGET_WINDOWS", 1)
        if self.loop_id is None:
            self.loop_id = xp.createFlightLoop(self.loop_callback, phase=1)
            xp.scheduleFlightLoop(self.loop_id, interval=DEFAULT_SCHEDULE)
            log.info("flight loop created, ID %s", self.loop_id)
        return 1

    def XPluginDisable(self) -> None:
        # no flight loop while disabled: Enable creates it again
        self.destroy_flight_loop()

    def destroy_flight_loop(self) -> None:
        if self.loop_id is not None:
            xp.destroyFlightLoop(self.loop_id)
            self.loop_id = None

    def XPluginStop(self) -> None:
        """Called once by X-Plane on quit (or when plugins are exiting as part of reload)"""
        self.destroy_flight_loop()
        self.executor.shutdown(wait=False, cancel_futures=True)
        for window in (self.details, self.datis):
            if window:
                window.destroy()
        xp.destroyMenu(self.main_menu)
        log.info("flight loop, widgets and menu destroyed, exiting ...")
