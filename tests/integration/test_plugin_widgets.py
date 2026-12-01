"""The two windows as the user uses them: X-Plane calls the widget callbacks the plugin registered"""

import json
from datetime import UTC, datetime

import pytest

import PI_SimBrief2Zibo.PI_SimBrief2Zibo as pi
from integration.conftest import CESSNA, ZIBO, ManualExecutor, loop
from PI_SimBrief2Zibo.scripts import atis

NOW = datetime(2026, 11, 28, 9, 24, tzinfo=UTC)


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    """The saved atis.guru pages are from 2026-11-28 09:24 UTC: the age is computed from then"""
    monkeypatch.setattr(pi, 'describe_stamp', lambda stamp: atis.describe_stamp(stamp, NOW))


def poke(xp, window, message=0, param1=0):
    """What X-Plane does all the time: send a message to the widget"""
    return xp.send_widget_message(window.widget, message, param1)


def click(xp, window, button):
    return poke(xp, window, xp.Msg_PushButtonPressed, button)


def get_ofp(plugin):
    loop(plugin)
    loop(plugin)
    assert plugin.fp_checked


def shown(xp, widget_id):
    return xp.isWidgetVisible(widget_id)


def text(xp, widget_ids):
    return [xp.getWidgetDescriptor(w) for w in widget_ids]


# ---- opening the windows ----------------------------------------------------------------------------------------------

def test_the_details_window_opens_from_the_menu_and_only_once(plugin, xp):
    (menu,) = xp.menus.values()
    menu['handler'](None, 1)
    window = plugin.details
    assert window is not None and xp.windows[window.window].visible
    window.hide_window()
    menu['handler'](None, 1)  # menu again: the same window, visible again
    assert plugin.details is window and xp.windows[window.window].visible
    assert len([w for w in xp.widgets.values() if w.is_root]) == 1


def test_the_datis_window_opens_from_the_menu(plugin, xp):
    xp.menus[next(iter(xp.menus))]['handler'](None, 2)
    assert plugin.datis is not None and xp.windows[plugin.datis.window].visible


def test_the_commands_toggle_the_windows(plugin, xp):
    toggle = xp.commands['simbrief2zibo/details_window_toggle']
    toggle(0, 0)  # first time: opens it
    assert xp.windows[plugin.details.window].visible
    toggle(0, 0)
    assert not xp.windows[plugin.details.window].visible
    toggle(1, 0)  # only the first phase of the command counts
    assert not xp.windows[plugin.details.window].visible
    toggle(0, 0)
    assert xp.windows[plugin.details.window].visible

    xp.commands['simbrief2zibo/datis_window_toggle'](0, 0)
    assert xp.windows[plugin.datis.window].visible


def test_opening_the_datis_window_twice_and_toggling_it(plugin, xp):
    plugin.show_datis()
    window = plugin.datis
    window.hide_window()
    plugin.show_datis()  # from the menu again: the same window, visible again
    assert plugin.datis is window and xp.windows[window.window].visible

    toggle = xp.commands['simbrief2zibo/datis_window_toggle']
    toggle(0, 0)
    assert not xp.windows[window.window].visible
    toggle(1, 0)  # only the first phase counts
    assert not xp.windows[window.window].visible
    toggle(0, 0)
    assert xp.windows[window.window].visible


def test_the_window_shows_the_pilot_id_the_plugin_has(plugin, xp):
    plugin.show_details()
    assert text(xp, [plugin.details.pilot_id_caption]) == ['462802'] and shown(xp, plugin.details.edit_button)


def test_without_a_pilot_id_the_window_asks_for_it(make_plugin, xp):
    plugin = make_plugin()
    plugin.show_details()
    assert shown(xp, plugin.details.pilot_id_input) and shown(xp, plugin.details.save_button)


# ---- details window --------------------------------------------------------------------------------------------------

def test_before_the_ofp_the_content_is_hidden_and_the_message_is_shown(plugin, xp):
    plugin.show_details()
    loop(plugin)
    poke(xp, plugin.details)
    assert text(xp, [plugin.details.info_line]) == ['starting SimBrief query ...']
    assert not shown(xp, plugin.details.content_subwindow) and not shown(xp, plugin.details.reload_button)


def test_after_the_ofp_the_window_shows_it(plugin, xp):
    plugin.show_details()
    get_ofp(plugin)
    poke(xp, plugin.details)
    w = plugin.details
    assert text(xp, [w.info_line]) == ['All set!']
    lines = text(xp, w.content_lines)
    assert lines[:2] == ['CALLSIGN: NOZ413', 'CO ROUTE: ENALENGM'] and lines[3] == 'PAX: 147'
    assert shown(xp, w.content_subwindow) and shown(xp, w.reload_button)


def test_the_reload_button_is_hidden_in_flight(plugin, xp):
    plugin.show_details()
    get_ofp(plugin)
    xp.set_engines(True)
    loop(plugin)
    poke(xp, plugin.details)
    assert not shown(xp, plugin.details.reload_button)
    assert text(xp, [plugin.details.info_line]) == ['Have a nice flight!']


def test_the_reload_button_asks_for_a_new_query(plugin, xp, web):
    plugin.show_details()
    get_ofp(plugin)
    poke(xp, plugin.details)
    assert click(xp, plugin.details, plugin.details.reload_button) == 1
    assert not plugin.fp_checked and plugin.details_message == 'OFP reload requested'
    get_ofp(plugin)
    assert plugin.details_message == 'No new OFP available'


def test_the_content_is_hidden_when_the_aircraft_is_not_a_737(plugin, xp):
    plugin.show_details()
    get_ofp(plugin)
    poke(xp, plugin.details)
    xp.set_aircraft(CESSNA)
    poke(xp, plugin.details)
    assert not shown(xp, plugin.details.content_subwindow)
    xp.set_aircraft(ZIBO)
    poke(xp, plugin.details)
    assert shown(xp, plugin.details.content_subwindow)


def test_close_box_hides_the_window(plugin, xp):
    plugin.show_details()
    assert poke(xp, plugin.details, xp.Message_CloseButtonPushed) == 1
    assert not xp.windows[plugin.details.window].visible


def test_pop_out_button(plugin, xp):
    plugin.show_details()
    click(xp, plugin.details, plugin.details.popout_button)
    assert xp.windowIsPoppedOut(plugin.details.window)
    click(xp, plugin.details, plugin.details.popout_button)
    assert not xp.windowIsPoppedOut(plugin.details.window)


def test_messages_the_plugin_does_not_care_about(plugin, xp):
    plugin.show_details()
    assert poke(xp, plugin.details, xp.Msg_Draw if False else 12345) == 0


# ---- settings -------------------------------------------------------------------------------------------------------

def type_pilot_id(xp, window, value):
    xp.setWidgetDescriptor(window.pilot_id_input, value)
    return click(xp, window, window.save_button)


def test_saving_a_pilot_id(make_plugin, xp, prefs):
    plugin = make_plugin()
    plugin.show_details()
    assert type_pilot_id(xp, plugin.details, ' 462802 ') == 1
    assert plugin.pilot_id == 462802 and plugin.details_message == 'settings saved'
    assert json.loads((prefs / 'simbrief2zibo.prf').read_text(encoding='utf-8')) == {'settings': {'pilot_id': 462802}}
    w = plugin.details
    assert text(xp, [w.pilot_id_caption]) == ['462802'] and shown(xp, w.edit_button) and not shown(xp, w.save_button)


def test_the_saved_pilot_id_is_there_at_the_next_start(make_plugin, xp):
    first = make_plugin()
    first.show_details()
    type_pilot_id(xp, first.details, '1234')
    assert make_plugin().pilot_id == 1234


@pytest.mark.parametrize('value', ['', 'abc', '12 34', '-5', '12.5', '4x'])
def test_a_pilot_id_that_is_not_a_number_is_refused(value, make_plugin, xp, prefs):
    plugin = make_plugin()
    plugin.show_details()
    type_pilot_id(xp, plugin.details, value)
    assert plugin.pilot_id is None and plugin.details_message == 'pilotID has to be a number'
    assert text(xp, [plugin.details.pilot_id_input]) == [''] and not (prefs / 'simbrief2zibo.prf').exists()
    assert shown(xp, plugin.details.save_button)


def test_a_settings_file_that_cannot_be_written(make_plugin, xp, prefs):
    plugin = make_plugin()
    (prefs / 'simbrief2zibo.prf').mkdir()  # a folder where the file should be
    plugin.show_details()
    type_pilot_id(xp, plugin.details, '42')
    assert plugin.pilot_id is None and plugin.details_message == 'Error saving settings'
    assert any('settings not saved' in m for m in xp.logged)


def test_change_puts_the_id_back_in_the_field(plugin, xp):
    plugin.show_details()
    click(xp, plugin.details, plugin.details.edit_button)
    w = plugin.details
    assert plugin.pilot_id is None and text(xp, [w.pilot_id_input]) == ['462802']
    assert shown(xp, w.pilot_id_input) and shown(xp, w.save_button) and not shown(xp, w.edit_button)
    loop(plugin)
    assert plugin.details_message == 'SimBrief PilotID required'


def test_saving_a_new_id_after_a_refusal_starts_asking_simbrief_again(plugin, xp, web):
    plugin.show_details()
    web.ofp_status = 400
    web.ofp_body = '<OFP><fetch><status>Error: Unknown UserID</status></fetch></OFP>'
    loop(plugin)
    loop(plugin)
    assert plugin.refused_id == 462802
    calls = len(web.calls)
    loop(plugin)
    assert len(web.calls) == calls  # nothing is asked while the id is refused

    click(xp, plugin.details, plugin.details.edit_button)
    web.ofp_status = 200
    type_pilot_id(xp, plugin.details, '77')
    assert plugin.refused_id is None
    get_ofp(plugin)
    assert web.count('userid=77') == 1 and plugin.details_message == 'All set!'


def test_saving_the_same_refused_id_again_is_a_retry(plugin, xp, web):
    plugin.show_details()
    web.ofp_status = 400
    web.ofp_body = '<OFP><fetch><status>Error: Unknown UserID</status></fetch></OFP>'
    loop(plugin)
    loop(plugin)
    click(xp, plugin.details, plugin.details.edit_button)
    type_pilot_id(xp, plugin.details, '462802')
    loop(plugin)
    assert plugin.ofp_task is not None


# ---- D-ATIS window ---------------------------------------------------------------------------------------------------

@pytest.fixture
def datis(plugin, xp, web, atis_html):
    """D-ATIS window open, OFP ENAL -> ENGM loaded, atis.guru answering with the ESSA page"""
    plugin.show_datis()
    web.atis_html = atis_html('dep-arr-eu')
    get_ofp(plugin)
    poke(xp, plugin.datis)
    return plugin


def serve(xp, plugin):
    """X-Plane keeps sending messages to the widget. The handler starts the query on one,
    collects its answer on the next, and the window shows the answer on the one after"""
    for _ in range(3):
        poke(xp, plugin.datis)


def test_the_buttons_show_the_airports_of_the_ofp(datis, xp):
    w = datis.datis
    assert text(xp, [w.dep_button, w.arr_button]) == ['ENAL', 'ENGM']
    assert shown(xp, w.dep_button) and shown(xp, w.arr_button)


def test_no_buttons_without_an_ofp(plugin, xp):
    plugin.show_datis()
    poke(xp, plugin.datis)
    assert not shown(xp, plugin.datis.dep_button) and not shown(xp, plugin.datis.arr_button)


def test_buttons_come_back_after_a_visit_to_another_aircraft(datis, xp):
    """Regression: they stayed hidden when the airports had not changed"""
    w = datis.datis
    xp.set_aircraft(CESSNA)
    poke(xp, w)
    assert not shown(xp, w.dep_button) and not shown(xp, w.arr_button)
    xp.set_aircraft(ZIBO)
    poke(xp, w)
    assert shown(xp, w.dep_button) and shown(xp, w.arr_button)
    assert text(xp, [w.dep_button, w.arr_button]) == ['ENAL', 'ENGM']


def test_destination_button_shows_the_arrival_atis(datis, xp):
    w = datis.datis
    assert click(xp, w, w.arr_button) == 1
    assert datis.datis_request == ('ENGM', 'destination')
    serve(xp, datis)
    assert text(xp, [w.info_line]) == ['ENGM D-ATIS 0909Z (15 min old):']
    assert text(xp, w.content_lines)[:3] == ['ESSA ARR ATIS W', '0850Z ILS.', 'RWY 26']
    assert shown(xp, w.content_subwindow)


def test_origin_button_shows_the_departure_atis(datis, xp):
    w = datis.datis
    click(xp, w, w.dep_button)
    serve(xp, datis)
    assert text(xp, [w.info_line]) == ['ENAL D-ATIS 0559Z (3 h old):']
    assert text(xp, w.content_lines)[:2] == ['ESSA DEP ATIS O', '0550Z RWY 19R']


def test_long_text_is_wrapped_to_the_window(datis, xp, atis_html, web):
    web.atis_html = atis_html('dep-arr-us')  # the departure ATIS is one very long line
    w = datis.datis
    click(xp, w, w.dep_button)
    serve(xp, datis)
    shown_lines = [line for line in text(xp, w.content_lines) if line != '--']
    assert len(shown_lines) > 3
    assert all(len(line) * 6 < w.content_width for line in shown_lines)
    assert ' '.join(shown_lines).split()[:4] == ['KJFK', 'DEP', 'ATIS', 'W']


def test_an_old_atis_is_flagged_instead_of_aged(datis, xp, web, atis_html):
    web.atis_html = atis_html('arr-eu')  # collected a month before the others
    w = datis.datis
    click(xp, w, w.arr_button)
    serve(xp, datis)
    assert text(xp, [w.info_line]) == ['ENGM D-ATIS 20 Oct 0802Z (*** MORE THAN 6 HOURS OLD ***):']
    assert 'min old' not in datis.datis_message and 'h old' not in datis.datis_message


def test_no_atis_for_the_airport(datis, xp, web, atis_html):
    web.atis_html = atis_html('arr-eu')  # no departure ATIS
    w = datis.datis
    click(xp, w, w.dep_button)
    serve(xp, datis)
    assert text(xp, [w.info_line]) == ['D-ATIS not available for ENAL'] and not shown(xp, w.content_subwindow)


def test_the_server_is_down(datis, xp, web):
    web.atis_status = 503
    w = datis.datis
    click(xp, w, w.arr_button)
    serve(xp, datis)
    assert text(xp, [w.info_line]) == ['Error retrieving D-ATIS']
    assert any('D-ATIS error for ENGM' in m and '503' in m for m in xp.logged)


def test_a_bug_in_the_atis_worker_is_reported(datis, xp, monkeypatch):
    def bug(*args):
        raise RuntimeError('a bug')
    monkeypatch.setattr(pi, 'fetch_atis', bug)
    w = datis.datis
    click(xp, w, w.arr_button)
    serve(xp, datis)
    assert text(xp, [w.info_line]) == ['An unknown error occurred']
    assert any('unmanaged error in D-ATIS task' in m and 'RuntimeError: a bug' in m for m in xp.logged)


def test_a_new_request_clears_the_old_text_at_once(datis, xp):
    w = datis.datis
    click(xp, w, w.arr_button)
    serve(xp, datis)
    assert text(xp, w.content_lines)[0] == 'ESSA ARR ATIS W'
    datis.executor = ManualExecutor()  # the next answer takes its time
    click(xp, w, w.dep_button)
    poke(xp, w)  # the query starts
    poke(xp, w)  # the window shows it
    assert text(xp, [w.info_line]) == ['Starting D-ATIS query ...']
    assert text(xp, w.content_lines)[0] == '--' and not shown(xp, w.content_subwindow)


def test_a_click_while_a_query_runs_is_served_afterwards_with_its_own_label(datis, xp):
    w = datis.datis
    datis.executor = ManualExecutor()
    click(xp, w, w.dep_button)
    poke(xp, w)  # ORIG query running
    click(xp, w, w.arr_button)  # DEST asked meanwhile
    poke(xp, w)
    assert len(datis.executor.pending) == 1  # still only one query at a time

    datis.executor.run_pending()
    poke(xp, w)  # collects ORIG
    poke(xp, w)  # shows it
    assert text(xp, [w.info_line]) == ['ENAL D-ATIS 0559Z (3 h old):']
    # the DEST request that waited has started in that same message: the ORIG text was on screen for a frame
    assert datis.datis_request is None and datis.datis_task is not None
    datis.executor.run_pending()
    poke(xp, w)
    poke(xp, w)
    assert text(xp, [w.info_line]) == ['ENGM D-ATIS 0909Z (15 min old):']
    assert text(xp, w.content_lines)[0] == 'ESSA ARR ATIS W'


def test_the_datis_window_close_box_and_pop_out(datis, xp):
    w = datis.datis
    assert poke(xp, w, xp.Message_CloseButtonPushed) == 1 and not xp.windows[w.window].visible
    click(xp, w, w.popout_button)
    assert xp.windowIsPoppedOut(w.window)


def test_atis_requests_do_nothing_without_an_ofp(plugin, xp):
    plugin.show_datis()
    click(xp, plugin.datis, plugin.datis.dep_button)
    assert plugin.datis_request is None
