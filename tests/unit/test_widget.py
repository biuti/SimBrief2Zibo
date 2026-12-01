"""widget.py on the fake X-Plane: what the user would see in the windows"""

import pytest

from PI_SimBrief2Zibo.scripts import widget
from PI_SimBrief2Zibo.scripts.widget import ATIS_WIDTH, DETAILS_WIDTH, AtisWindow, DetailsWindow, FloatingWidget, wrap_lines


# ---- wrap_lines ---------------------------------------------------------------------------------------------
# the fake measures 6 pixels per character

def test_text_that_fits_stays_on_one_line():
    assert wrap_lines('hello world', 200) == ['hello world']


def test_words_move_to_the_next_line_when_they_do_not_fit():
    assert wrap_lines('hello world', 60) == ['hello', 'world']  # 11 characters = 66 px
    assert wrap_lines('one two three four', 80) == ['one two three', 'four']  # 13 characters = 78 px still fit
    assert wrap_lines('one two three four', 50) == ['one two', 'three', 'four']


def test_a_word_wider_than_the_window_gets_its_own_line():
    assert wrap_lines('a verylongwordindeed b', 30) == ['a', 'verylongwordindeed', 'b']


def test_line_breaks_are_kept_and_blank_lines_too():
    assert wrap_lines('first\n\nsecond', 200) == ['first', '', 'second']


def test_leading_blanks_are_dropped():
    assert wrap_lines('  INDENTED TEXT', 200) == ['INDENTED TEXT']


def test_empty_text_has_no_lines():
    assert wrap_lines('', 100) == []


def test_the_measure_can_be_replaced():
    assert wrap_lines('aa bb cc', 7, measure=len) == ['aa bb', 'cc']  # one pixel per character: 'aa bb' = 5 < 7, 'aa bb cc' = 8


def test_no_word_is_ever_lost_or_reordered():
    text = 'ESSA ARR ATIS W 0850Z ILS RWY 26 RWYCC 5 5 5 ISSUED AT 0414 RWY 100 PCT WET CHEMICALLY TREATED'
    for width in (40, 61, 100, 250, 1000):
        lines = wrap_lines(text, width)
        assert ' '.join(lines).split() == text.split()
        assert all(len(line) * 6 < width or ' ' not in line for line in lines)


# ---- geometry -------------------------------------------------------------------------------------------------

def test_a_line_is_the_font_height_plus_four():
    assert FloatingWidget.LINE == 12 + 4
    assert FloatingWidget.cr() == FloatingWidget.LINE + FloatingWidget.MARGIN


# ---- details window ---------------------------------------------------------------------------------------------

@pytest.fixture
def details(xp):
    return DetailsWindow(100, 400, 462802)


@pytest.fixture
def details_without_id(xp):
    return DetailsWindow(100, 400, None)


def visible(xp, widget_id):
    return xp.isWidgetVisible(widget_id)


def test_the_details_window_is_created(xp, details):
    assert xp.windows[details.window].title == f'SimBrief2Zibo v{widget.__version__}'
    assert xp.widgets[details.widget].rect[2] - xp.widgets[details.widget].rect[0] == DETAILS_WIDTH
    assert xp.widgets[details.widget].is_root


def test_with_a_pilot_id_it_shows_the_id_and_the_change_button(xp, details):
    assert xp.getWidgetDescriptor(details.pilot_id_caption) == '462802'
    assert visible(xp, details.pilot_id_caption) and visible(xp, details.edit_button)
    assert not visible(xp, details.pilot_id_input) and not visible(xp, details.save_button)


def test_without_a_pilot_id_it_asks_for_one(xp, details_without_id):
    w = details_without_id
    assert visible(xp, w.pilot_id_input) and visible(xp, w.save_button)
    assert not visible(xp, w.pilot_id_caption) and not visible(xp, w.edit_button)
    assert xp.keyboard_focus[-1] == w.pilot_id_input


def test_setup_widget_switches_between_the_two_states(xp, details):
    details.setup_widget(None)
    assert visible(xp, details.pilot_id_input) and not visible(xp, details.edit_button)
    details.setup_widget(1234)
    assert xp.getWidgetDescriptor(details.pilot_id_caption) == '1234'
    assert visible(xp, details.edit_button) and not visible(xp, details.pilot_id_input)


def test_reload_button_starts_hidden_and_follows_set_reload_visible(xp, details):
    assert not visible(xp, details.reload_button)
    details.set_reload_visible(True)
    assert visible(xp, details.reload_button)
    details.set_reload_visible(False)
    assert not visible(xp, details.reload_button)


def test_info_line(xp, details):
    details.check_info_line('All set!')
    assert xp.getWidgetDescriptor(details.info_line) == 'All set!'
    details.check_info_line('No new OFP available')
    assert xp.getWidgetDescriptor(details.info_line) == 'No new OFP available'


def test_the_info_line_is_created_once(xp, details):
    count = len(xp.widgets)
    top = details.top
    details.add_info_line()
    assert len(xp.widgets) == count and details.top == top


def test_info_line_never_changes_visibility(xp, details):
    xp.hideWidget(details.info_line)
    details.check_info_line('x')
    assert not visible(xp, details.info_line)


# ---- content lines ------------------------------------------------------------------------------------------------

def test_content_lines_start_as_placeholders(xp, details):
    assert details.content_lines and all(xp.getWidgetDescriptor(w) == '--' for w in details.content_lines)
    assert xp.getWidgetDescriptor(details.content_title) == 'OFP info:'


def test_content_lines_are_updated_in_order(xp, details):
    details.check_content_widget(['CALLSIGN: NOZ413', 'PAX: 137'])
    assert [xp.getWidgetDescriptor(w) for w in details.content_lines[:3]] == ['CALLSIGN: NOZ413', 'PAX: 137', '--']


def test_more_text_than_lines_is_cut_not_an_error(xp, details):
    details.check_content_widget([f'line {n}' for n in range(len(details.content_lines) + 5)])
    assert xp.getWidgetDescriptor(details.content_lines[-1]) == f'line {len(details.content_lines) - 1}'


def test_clear_content_widget(xp, details):
    details.check_content_widget(['a', 'b'])
    details.clear_content_widget()
    assert all(xp.getWidgetDescriptor(w) == '--' for w in details.content_lines)


def test_content_can_be_hidden_and_shown(xp, details):
    everything = [details.content_subwindow, details.content_title, *details.content_lines]
    details.hide_content_widget()
    assert not any(visible(xp, w) for w in everything)
    details.show_content_widget()
    assert all(visible(xp, w) for w in everything)


def test_content_width_is_inside_the_window(xp, details):
    assert 0 < details.content_width < DETAILS_WIDTH


# ---- descriptors: the widget has to be shown even if its text did not change ------------------------------------------

def test_check_descriptor_sets_only_when_the_text_changed(xp, details):
    xp.setWidgetDescriptor(details.info_line, 'same')
    details.check_descriptor(details.info_line, 'same')
    assert xp.getWidgetDescriptor(details.info_line) == 'same'
    details.check_descriptor(details.info_line, 'other')
    assert xp.getWidgetDescriptor(details.info_line) == 'other'


def test_check_descriptor_shows_a_hidden_widget_even_when_the_text_is_the_same(xp, details):
    """Regression: the D-ATIS buttons stayed hidden after switching aircraft away and back"""
    xp.setWidgetDescriptor(details.info_line, 'ENAL')
    xp.hideWidget(details.info_line)
    details.check_descriptor(details.info_line, 'ENAL', show=True)
    assert visible(xp, details.info_line)


def test_a_text_that_is_part_of_the_old_one_is_still_an_update(xp, details):
    """Regression: the check used to be 'new text in old text'"""
    xp.setWidgetDescriptor(details.info_line, 'PAX: 150')
    details.check_descriptor(details.info_line, 'PAX: 15')
    assert xp.getWidgetDescriptor(details.info_line) == 'PAX: 15'


# ---- window handling -----------------------------------------------------------------------------------------------------

def test_hide_show_and_toggle_the_window(xp, details):
    assert xp.getWindowIsVisible(details.window)
    details.hide_window()
    assert not xp.getWindowIsVisible(details.window)
    details.set_window_visible()
    assert xp.getWindowIsVisible(details.window)
    details.toggle_window()
    assert not xp.getWindowIsVisible(details.window)
    details.toggle_window()
    assert xp.getWindowIsVisible(details.window)


def test_showing_the_window_brings_back_the_close_box(xp, details):
    details.hide_window()
    xp.setWidgetProperty(details.widget, xp.Property_MainWindowHasCloseBoxes, 0)
    details.set_window_visible()
    assert xp.getWidgetProperty(details.widget, xp.Property_MainWindowHasCloseBoxes) == 1


def test_pop_out_and_back(xp, details):
    arrow = lambda: xp.getWidgetProperty(details.popout_button, xp.Property_ButtonType)
    boxes = lambda: xp.getWidgetProperty(details.widget, xp.Property_MainWindowHasCloseBoxes)
    assert arrow() == xp.LittleUpArrow and boxes() == 1

    details.switch_window_position()
    assert xp.windowIsPoppedOut(details.window) and arrow() == xp.LittleDownArrow and boxes() == 0

    details.switch_window_position()
    assert not xp.windowIsPoppedOut(details.window) and arrow() == xp.LittleUpArrow and boxes() == 1


def test_destroy_removes_the_widgets_and_the_window(xp, details):
    window = details.window
    details.destroy()
    assert not xp.widgets and window not in xp.windows


# ---- D-ATIS window ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def atis(xp):
    return AtisWindow(100, 800)


def test_atis_window_is_twice_as_wide(xp, atis):
    rect = xp.widgets[atis.widget].rect
    assert rect[2] - rect[0] == ATIS_WIDTH == 2 * DETAILS_WIDTH
    assert xp.windows[atis.window].title == 'D-ATIS widget'


def test_atis_buttons_start_hidden_with_their_labels(xp, atis):
    assert (xp.getWidgetDescriptor(atis.dep_button), xp.getWidgetDescriptor(atis.arr_button)) == ('ORIG', 'DEST')
    assert not visible(xp, atis.dep_button) and not visible(xp, atis.arr_button)


def test_atis_buttons_visibility(xp, atis):
    atis.set_buttons_visible(True)
    assert visible(xp, atis.dep_button) and visible(xp, atis.arr_button)
    atis.set_buttons_visible(False)
    assert not visible(xp, atis.dep_button) and not visible(xp, atis.arr_button)


def test_atis_content_area_is_wider_than_the_details_one(xp, atis, details):
    assert atis.content_width > details.content_width
    assert atis.content_title is None and atis.content_lines
