"""PythonInterface: start-up, the flight loop state machine, commands, X-Plane lifecycle.
Workers run synchronously: a loop that starts a query finds the answer ready on the next loop."""

import json

import pytest
import requests

import expected
import PI_SimBrief2Zibo.PI_SimBrief2Zibo as pi
from integration.conftest import CESSNA, LEVELUP, ZIBO, ManualExecutor, loop
from PI_SimBrief2Zibo.scripts import __version__, simbrief
from PI_SimBrief2Zibo.scripts.dref import Dref


def fetch_error(text):
    return f'<OFP><fetch><userid>1</userid><static_id/><status>{text}</status><time>0.06</time></fetch></OFP>'


def get_ofp(plugin):
    """Two loops: the query, then its answer"""
    loop(plugin)
    loop(plugin)
    assert plugin.fp_checked


# ---- start-up ---------------------------------------------------------------------------------------------------

def test_xplugin_start(make_plugin):
    assert make_plugin().XPluginStart() == (f'SimBrief2Zibo - v{__version__}', 'xppython3.simbrief2zibo', pi.DESC)


def test_no_settings_file_no_pilot_id(make_plugin):
    assert make_plugin().pilot_id is None


def test_settings_are_read_from_the_preferences_folder(make_plugin, prefs):
    (prefs / 'simbrief2zibo.prf').write_text(json.dumps({'settings': {'pilot_id': 462802}}), encoding='utf-8')
    assert make_plugin().pilot_id == 462802


@pytest.mark.parametrize('content', ['{not json', '', '[]', '{}', '{"settings": null}', '{"settings": {}}',
                                     '{"settings": {"pilot_id": "abc"}}', '{"settings": {"pilot_id": null}}'])
def test_a_corrupted_settings_file_does_not_stop_the_plugin(content, make_plugin, prefs):
    (prefs / 'simbrief2zibo.prf').write_text(content, encoding='utf-8')
    assert make_plugin().pilot_id is None


def test_the_menu_and_the_commands(make_plugin, xp):
    make_plugin()
    (menu,) = xp.menus.values()
    assert menu['name'] == 'SimBrief2Zibo' and [item for item, _ in menu['items']] == ['OFP Details', 'D-ATIS']
    assert set(xp.commands) == {'simbrief2zibo/details_window_toggle', 'simbrief2zibo/reload_simbrief_ofp',
                                'simbrief2zibo/datis_window_toggle'}


def test_without_datis_there_is_no_datis_menu_or_command(make_plugin, xp, monkeypatch):
    monkeypatch.setattr(pi, 'DATIS', None)
    make_plugin()
    (menu,) = xp.menus.values()
    assert [item for item, _ in menu['items']] == ['OFP Details']
    assert set(xp.commands) == {'simbrief2zibo/details_window_toggle', 'simbrief2zibo/reload_simbrief_ofp'}


# ---- aircraft -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('path, name', [(ZIBO, 'Zibo'), (LEVELUP, 'LevelUp'), (CESSNA, None)])
def test_aircraft_detection(path, name, make_plugin):
    plugin = make_plugin(aircraft=path)
    assert plugin.aircraft_detected is (name is not None) and plugin.aircraft == name
    assert isinstance(plugin.dref, Dref) is (name is not None)


def test_changing_aircraft_creates_and_drops_the_datarefs(make_plugin, xp):
    plugin = make_plugin(aircraft=CESSNA)
    assert plugin.dref is None
    xp.set_aircraft(ZIBO)
    assert plugin.aircraft_detected and plugin.dref is not None
    xp.set_aircraft(CESSNA)
    assert not plugin.aircraft_detected and plugin.dref is None


def test_detecting_the_aircraft_replaces_the_not_detected_message(make_plugin, xp):
    plugin = make_plugin(pilot_id=1, aircraft=CESSNA)
    loop(plugin)
    assert plugin.details_message == 'Aircraft not detected'
    xp.set_aircraft(LEVELUP)
    assert plugin.aircraft_detected
    assert plugin.details_message == 'LevelUp detected'


@pytest.mark.parametrize('on_ground, engines, at_gate', [(True, False, True), (True, True, False), (False, False, False), (False, True, False)])
def test_at_gate_is_on_the_ground_with_the_engines_off(on_ground, engines, at_gate, plugin, xp):
    assert plugin.aircraft_detected  # the datarefs exist once the aircraft is detected, as in the flight loop
    xp.set_ground(on_ground)
    xp.set_engines(engines)
    assert plugin.at_gate is at_gate


def test_a_dataref_that_went_away_is_not_at_gate(plugin, xp):
    class Gone:
        @property
        def value(self):
            raise SystemError('dataref no longer valid')
    assert plugin.aircraft_detected
    plugin.dref._on_ground = Gone()
    assert plugin.at_gate is False


# ---- the flight loop ------------------------------------------------------------------------------------------------

def test_no_aircraft_nothing_to_do(make_plugin, web):
    plugin = make_plugin(pilot_id=1, aircraft=CESSNA)
    assert loop(plugin) == 75
    assert plugin.details_message == 'Aircraft not detected' and not web.calls


def test_no_pilot_id_asks_for_it(make_plugin, web):
    plugin = make_plugin()
    assert loop(plugin) == 75
    assert plugin.details_message == 'SimBrief PilotID required' and not web.calls


def test_the_first_loops_query_simbrief_and_collect_the_answer(plugin, web, plans):
    assert loop(plugin) == 3  # a query was started: look again soon
    assert plugin.details_message == 'starting SimBrief query ...' and plugin.ofp_task is not None
    assert not plugin.fp_checked

    assert loop(plugin) == 15
    assert plugin.ofp_task is None and plugin.fp_checked
    assert plugin.details_message == 'All set!'
    assert plugin.request_id == web.ofp.split('<request_id>')[1].split('<')[0]
    assert plugin.flight.callsign == expected.CALLSIGN
    assert (plans / 'b738x.xml').exists()


def test_once_the_ofp_is_checked_the_loop_stays_quiet(plugin, web):
    get_ofp(plugin)
    calls = len(web.calls)
    for _ in range(5):
        assert loop(plugin) == 15
    assert len(web.calls) == calls


def test_engines_started_means_flight_and_a_long_schedule(plugin, xp):
    get_ofp(plugin)
    xp.set_engines(True)
    assert loop(plugin) == 150
    assert plugin.flight_started and plugin.details_message == 'Have a nice flight!'


def test_engines_started_before_the_ofp_arrived_also_starts_the_flight(plugin, xp, web):
    loop(plugin)  # query started
    xp.set_engines(True)
    assert loop(plugin) == 150
    assert plugin.flight_started and plugin.ofp_task is None and not plugin.fp_checked


def test_airborne_is_flight_too(plugin, xp):
    get_ofp(plugin)
    xp.set_ground(False)
    loop(plugin)
    assert plugin.flight_started
    xp.set_engines(True)
    loop(plugin)  # in flight the loop does nothing more
    assert plugin.flight_started and plugin.details_message == 'Have a nice flight!'


def test_a_late_answer_after_engine_start_is_ignored(make_plugin, xp, web):
    plugin = make_plugin(pilot_id=1)
    plugin.executor = ManualExecutor()
    loop(plugin)  # query started, no answer yet
    xp.set_engines(True)
    loop(plugin)
    plugin.executor.run_pending()  # the answer comes now
    loop(plugin)
    assert plugin.flight is None and not plugin.fp_checked and plugin.flight_started


def test_a_late_answer_is_not_used_for_the_next_turnaround(make_plugin, xp, web):
    plugin = make_plugin(pilot_id=1)
    plugin.executor = ManualExecutor()
    loop(plugin)
    xp.set_engines(True)
    loop(plugin)
    plugin.executor.run_pending()  # the answer of the first query arrives during the flight
    xp.set_engines(False)
    loop(plugin)  # turnaround
    loop(plugin)
    assert plugin.flight is None and not plugin.fp_checked
    assert len(plugin.executor.pending) == 1  # a new query was started: the old answer was not taken for it


def test_waiting_for_the_answer_does_not_start_a_second_query(make_plugin, web):
    plugin = make_plugin(pilot_id=1)
    plugin.executor = ManualExecutor()
    loop(plugin)
    for _ in range(3):
        loop(plugin)
    assert len(plugin.executor.pending) == 1
    plugin.executor.run_pending()
    loop(plugin)
    assert plugin.fp_checked and web.count('xml.fetcher.php') == 1


def test_turnaround_back_at_the_gate_looks_for_a_new_ofp(plugin, xp, web):
    get_ofp(plugin)
    xp.set_engines(True)
    loop(plugin)
    xp.set_engines(False)  # on the ground, engines off: at the gate again

    assert loop(plugin) == 15
    assert not plugin.flight_started and not plugin.fp_checked and plugin.flight is None
    assert plugin.details_message == 'Looking for a new OFP ...'
    old = plugin.request_id

    loop(plugin)  # asks SimBrief with the id of the last OFP
    loop(plugin)
    assert plugin.details_message == 'No new OFP available' and not plugin.fp_checked  # keeps looking
    assert plugin.request_id == old and web.calls[-1].endswith('userid=462802')


def test_a_new_ofp_after_the_turnaround_is_picked_up(plugin, xp, web, ofp_text):
    get_ofp(plugin)
    first = plugin.request_id
    xp.set_engines(True)
    loop(plugin)
    xp.set_engines(False)
    loop(plugin)
    web.ofp = ofp_text('ryr')
    get_ofp(plugin)
    assert plugin.request_id != first and plugin.flight.callsign == expected.CALLSIGN


def test_switching_to_another_aircraft_and_back(plugin, xp, web):
    get_ofp(plugin)
    calls = len(web.calls)
    xp.set_aircraft(CESSNA)
    assert loop(plugin) == 75 and plugin.details_message == 'Aircraft not detected'
    xp.set_aircraft(ZIBO)
    loop(plugin)
    # the OFP is still there: nothing is asked again. (The loop stays at 75 s until something needs doing.)
    assert plugin.fp_checked and plugin.flight and plugin.details_message == 'Zibo detected' and len(web.calls) == calls


# ---- reload ----------------------------------------------------------------------------------------------------------

def test_reload_asks_simbrief_again(plugin, web):
    get_ofp(plugin)
    xp_command = pi.xp.commands['simbrief2zibo/reload_simbrief_ofp']
    xp_command(0, 0)
    assert not plugin.fp_checked and plugin.details_message == 'OFP reload requested'
    get_ofp(plugin)  # no new OFP: the old one stays, and the loop is quiet again
    assert plugin.details_message == 'No new OFP available' and plugin.flight is not None
    assert web.count('.fms') == 1


def test_reload_picks_up_a_new_ofp(plugin, web, ofp_text):
    get_ofp(plugin)
    first = plugin.request_id
    web.ofp = ofp_text('aca')
    pi.xp.commands['simbrief2zibo/reload_simbrief_ofp'](0, 0)
    get_ofp(plugin)
    assert plugin.request_id != first and plugin.details_message == 'All set!'


@pytest.mark.parametrize('phase', [1, 2])
def test_reload_command_acts_on_the_first_phase_only(phase, plugin):
    get_ofp(plugin)
    pi.xp.commands['simbrief2zibo/reload_simbrief_ofp'](phase, 0)
    assert plugin.fp_checked


def test_reload_does_nothing_before_the_first_ofp(plugin):
    pi.xp.commands['simbrief2zibo/reload_simbrief_ofp'](0, 0)
    assert plugin.details_message == '' and not plugin.fp_checked


def test_reload_does_nothing_in_another_aircraft(make_plugin, xp):
    plugin = make_plugin(pilot_id=1)
    get_ofp(plugin)
    xp.set_aircraft(CESSNA)
    pi.xp.commands['simbrief2zibo/reload_simbrief_ofp'](0, 0)
    assert plugin.fp_checked


# ---- when SimBrief says no ---------------------------------------------------------------------------------------------

def test_a_refused_pilot_id_stops_the_polling(plugin, web):
    web.ofp_status, web.ofp_body = 400, fetch_error('Error: Unknown UserID')
    loop(plugin)
    loop(plugin)
    assert plugin.refused_id == 462802
    assert plugin.details_message == 'Error: is your pilotID correct?' and not plugin.fp_checked
    calls = len(web.calls)
    for _ in range(5):
        loop(plugin)
    assert len(web.calls) == calls and plugin.ofp_task is None
    assert plugin.details_message == 'Error: is your pilotID correct?'  # still on screen


def test_a_new_pilot_id_ends_the_refusal(plugin, web, ofp_text):
    web.ofp_status, web.ofp_body = 400, fetch_error('Error: Unknown UserID')
    loop(plugin)
    loop(plugin)
    web.ofp_status = 200
    plugin.refused_id = None  # what save_settings does (tested with the widgets)
    plugin.pilot_id = 77
    get_ofp(plugin)
    assert web.count('userid=77') == 1 and plugin.fp_checked


def test_no_ofp_on_simbrief_yet_keeps_polling_until_there_is_one(plugin, web, plans):
    """The normal case of a pilot at the gate who has not created the OFP yet"""
    web.ofp_status, web.ofp_body = 400, fetch_error('Error: No flight plan on file for the specified user')
    for _ in range(3):
        loop(plugin)
        loop(plugin)
        assert plugin.details_message == 'No OFP on SimBrief yet: create one'
        assert plugin.refused_id is None and not plugin.fp_checked
    assert web.count('xml.fetcher.php') == 3

    web.ofp_status = 200  # the pilot creates the OFP
    get_ofp(plugin)
    assert plugin.details_message == 'All set!' and (plans / 'b738x.xml').exists()


def test_a_connection_problem_keeps_retrying_and_recovers(plugin, web):
    web.error = requests.exceptions.ConnectionError('offline')
    for _ in range(3):
        loop(plugin)
        assert loop(plugin) == 15
        assert plugin.details_message == 'Error trying to connect to SimBrief' and plugin.refused_id is None
    assert web.count('xml.fetcher.php') == 3

    web.error = None
    get_ofp(plugin)
    assert plugin.details_message == 'All set!'


def test_a_bug_in_the_worker_is_reported_and_the_loop_goes_on(plugin, monkeypatch, xp):
    def bug(*args, **kwargs):
        raise RuntimeError('a bug')
    monkeypatch.setattr(simbrief.SimBrief, 'run', bug)
    loop(plugin)
    assert loop(plugin) == 15
    assert plugin.details_message == 'An unknown error occurred' and not plugin.fp_checked
    assert any('unmanaged error in SimBrief task' in m and 'RuntimeError: a bug' in m for m in xp.logged)
    loop(plugin)  # and it tries again
    assert plugin.ofp_task is not None


def test_a_normal_session_logs_no_error(plugin, xp, web):
    get_ofp(plugin)
    xp.set_engines(True)
    loop(plugin)
    xp.set_engines(False)
    loop(plugin)
    assert not [m for m in xp.logged if '***' in m or '** ' in m]


# ---- X-Plane lifecycle ---------------------------------------------------------------------------------------------------

def test_enable_creates_one_flight_loop(plugin, xp):
    assert plugin.XPluginEnable() == 1
    ((loop_id, flight_loop),) = xp.loops.items()
    assert flight_loop.interval == pi.DEFAULT_SCHEDULE and flight_loop.callback == plugin.loop_callback
    assert xp.features['XPLM_USE_NATIVE_WIDGET_WINDOWS'] == 1
    plugin.XPluginEnable()  # enabling twice must not leak a second loop
    assert len(xp.loops) == 1


def test_disable_and_enable_again(plugin, xp):
    plugin.XPluginEnable()
    plugin.XPluginDisable()
    assert not xp.loops and plugin.loop_id is None
    plugin.XPluginEnable()
    assert len(xp.loops) == 1


def test_disable_without_enable_is_fine(plugin, xp):
    plugin.XPluginDisable()
    assert not xp.loops


def test_the_flight_loop_registered_in_x_plane_runs_the_plugin(plugin, xp, web):
    plugin.XPluginEnable()
    (flight_loop,) = xp.loops.values()
    assert flight_loop.callback(0, 0, 0, None) == 3  # what X-Plane does
    assert plugin.ofp_task is not None


def test_stop_cleans_up(plugin, xp):
    plugin.XPluginEnable()
    plugin.show_details()
    plugin.show_datis()
    plugin.XPluginStop()
    assert not xp.loops and not xp.menus and not xp.widgets and not xp.windows


def test_stop_without_ever_being_enabled(plugin, xp):
    plugin.XPluginStop()
    assert not xp.menus


def test_stop_does_not_wait_for_a_running_query(make_plugin):
    plugin = make_plugin(pilot_id=1)
    plugin.executor = ManualExecutor()
    loop(plugin)
    plugin.XPluginStop()  # nothing hangs
