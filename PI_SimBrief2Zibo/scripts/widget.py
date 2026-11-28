"""X-Plane widget windows. Pure UI: state and decisions live in app.py."""

from . import __version__, xp

FONT = xp.Font_Proportional if xp else None
FONT_WIDTH, FONT_HEIGHT = xp.getFontDimensions(FONT)[:2] if xp else (10, 10)

DETAILS_WIDTH = 240
ATIS_WIDTH = DETAILS_WIDTH * 2


def wrap_lines(text: str, width: int, measure=None) -> list[str]:
    """Split text in lines that fit width pixels. Paragraphs (line breaks) are kept."""
    measure = measure or (lambda s: xp.measureString(FONT, s))
    result: list[str] = []
    for paragraph in text.splitlines():
        result.append('')
        for word in paragraph.split(' '):
            if measure(f"{result[-1]} {word}") < width:
                result[-1] = f"{result[-1]} {word}" if result[-1] else word
            else:
                result.append(word)
    return result


class FloatingWidget:

    LINE = FONT_HEIGHT + 4
    WIDTH = 240
    HEIGHT = 320
    MARGIN = 10
    HEADER = 16

    def __init__(self, title: str, x: int, y: int, width: int = WIDTH, height: int = HEIGHT) -> None:
        # main window internal margins
        self.left = x + self.MARGIN
        self.top = y - self.HEADER
        self.right = x + width - self.MARGIN
        self.bottom = y - height + self.MARGIN

        self.info_line: int | None = None
        self.content_subwindow: int | None = None
        self.content_title: int | None = None
        self.content_lines: list[int] = []

        # main widget
        self.widget = xp.createWidget(
            x, y, x + width, y - height,
            1, title, 1, 0, xp.WidgetClass_MainWindow
        )
        xp.setWidgetProperty(self.widget, xp.Property_MainWindowHasCloseBoxes, 1)
        xp.setWidgetProperty(self.widget, xp.Property_MainWindowType, xp.MainWindowStyle_Translucent)

        # window popout button
        self.popout_button = xp.createWidget(
            self.right - FONT_WIDTH, self.top, self.right, self.top - FONT_HEIGHT,
            1, "", 0, self.widget, xp.WidgetClass_Button
        )
        xp.setWidgetProperty(self.popout_button, xp.Property_ButtonType, xp.LittleUpArrow)

        # underlying window
        self.window = xp.getWidgetUnderlyingWindow(self.widget)
        xp.setWindowTitle(self.window, title)

        self.top -= 26

    # ---- geometry -------------------------------------------------------------------

    @classmethod
    def cr(cls) -> int:
        return cls.LINE + cls.MARGIN

    @property
    def content_width(self) -> int:
        left, _, right, _ = self.get_subwindow_margins()
        return right - left

    def get_height(self, lines: int | None = None) -> int:
        return self.LINE * lines + 2 * self.MARGIN if lines else self.top - self.bottom

    def get_subwindow_margins(self, lines: int | None = None) -> tuple[int, int, int, int]:
        height = self.get_height(lines)
        return self.left + self.MARGIN, self.top - self.MARGIN, self.right - self.MARGIN, self.top - height + self.MARGIN

    # ---- building blocks ------------------------------------------------------------

    def add_info_line(self) -> None:
        if self.info_line:
            return
        self.info_line = xp.createWidget(
            self.left, self.top, self.right, self.top - self.LINE,
            1, "", 0, self.widget, xp.WidgetClass_Caption
        )
        xp.setWidgetProperty(self.info_line, xp.Property_CaptionLit, 1)
        self.top -= self.cr()

    def add_button(self, text: str, subwindow: bool = False, align: str = 'left') -> int:
        width = int(xp.measureString(FONT, text)) + FONT_WIDTH * 4
        offset = self.MARGIN if subwindow else 0
        if align == 'left':
            left, right = self.left + offset, self.left + width + offset
        else:
            left, right = self.right - width - offset, self.right - offset
        return xp.createWidget(
            left, self.top, right, self.top - self.LINE,
            0, text, 0, self.widget, xp.WidgetClass_Button
        )

    def add_subwindow(self, lines: int | None = None) -> int:
        height = self.get_height(lines)
        return xp.createWidget(
            self.left, self.top, self.right, self.top - height,
            1, "", 0, self.widget, xp.WidgetClass_SubWindow
        )

    def add_content_widget(self, title: str = "", lines: int | None = None) -> None:
        self.content_subwindow = self.add_subwindow(lines=lines)
        left, top, right, bottom = self.get_subwindow_margins()
        if title:
            self.content_title = xp.createWidget(
                left, top, right, top - self.LINE,
                1, title, 0, self.widget, xp.WidgetClass_Caption
            )
            top -= self.cr()
        while top > bottom:
            self.content_lines.append(xp.createWidget(
                left, top, right, top - self.LINE,
                1, '--', 0, self.widget, xp.WidgetClass_Caption
            ))
            top -= self.LINE

    # ---- content --------------------------------------------------------------------

    def _content_widgets(self) -> list[int]:
        title = [self.content_title] if self.content_title else []
        return [self.content_subwindow, *title, *self.content_lines]

    def show_content_widget(self) -> None:
        if not xp.isWidgetVisible(self.content_subwindow):
            for w in self._content_widgets():
                xp.showWidget(w)

    def hide_content_widget(self) -> None:
        if xp.isWidgetVisible(self.content_subwindow):
            for w in self._content_widgets():
                xp.hideWidget(w)

    def check_content_widget(self, lines: list[str]) -> None:
        """Update only the lines that changed"""
        for widget, text in zip(self.content_lines, lines):
            self.check_descriptor(widget, text)

    def clear_content_widget(self) -> None:
        for widget in self.content_lines:
            xp.setWidgetDescriptor(widget, "--")

    def check_info_line(self, message: str) -> None:
        self.check_descriptor(self.info_line, message, show=False)

    @staticmethod
    def check_descriptor(widget: int, text: str, show: bool = False) -> None:
        if xp.getWidgetDescriptor(widget) != text:
            xp.setWidgetDescriptor(widget, text)
        if show and not xp.isWidgetVisible(widget):
            xp.showWidget(widget)

    # ---- window ---------------------------------------------------------------------

    def switch_window_position(self) -> None:
        if xp.windowIsPoppedOut(self.window):
            xp.setWindowPositioningMode(self.window, xp.WindowPositionFree)
            xp.setWidgetProperty(self.popout_button, xp.Property_ButtonType, xp.LittleUpArrow)
            xp.setWidgetProperty(self.widget, xp.Property_MainWindowHasCloseBoxes, 1)
        else:
            xp.setWindowPositioningMode(self.window, xp.WindowPopOut)
            xp.setWidgetProperty(self.popout_button, xp.Property_ButtonType, xp.LittleDownArrow)
            xp.setWidgetProperty(self.widget, xp.Property_MainWindowHasCloseBoxes, 0)

    def set_window_visible(self) -> None:
        if not xp.getWindowIsVisible(self.window):
            xp.setWidgetProperty(self.widget, xp.Property_MainWindowHasCloseBoxes, 1)
            xp.setWindowIsVisible(self.window, 1)

    def hide_window(self) -> None:
        xp.setWindowIsVisible(self.window, 0)

    def toggle_window(self) -> None:
        if xp.getWindowIsVisible(self.window):
            self.hide_window()
        else:
            self.set_window_visible()

    def destroy(self) -> None:
        xp.destroyWidget(self.widget, 1)


class DetailsWindow(FloatingWidget):
    """OFP details: SimBrief pilot ID, info line, RELOAD button, OFP content"""

    def __init__(self, x: int, y: int, pilot_id: int | None) -> None:
        super().__init__(f"SimBrief2Zibo v{__version__}", x, y, width=DETAILS_WIDTH)

        # PilotID sub window
        self.add_subwindow(lines=1)
        left, top, right, bottom = self.get_subwindow_margins(lines=1)
        xp.createWidget(left, top, left + 90, bottom, 1, 'Simbrief PilotID:', 0, self.widget, xp.WidgetClass_Caption)
        self.pilot_id_input = xp.createWidget(
            left + 88, top, left + 145, bottom, 1, "", 0, self.widget, xp.WidgetClass_TextField)
        xp.setWidgetProperty(self.pilot_id_input, xp.Property_MaxCharacters, 10)
        self.pilot_id_caption = xp.createWidget(
            left + 88, top, left + 145, bottom, 1, "", 0, self.widget, xp.WidgetClass_Caption)
        self.save_button = xp.createWidget(
            left + 148, top, right, bottom, 1, "SAVE", 0, self.widget, xp.WidgetClass_Button)
        self.edit_button = xp.createWidget(
            left + 148, top, right, bottom, 1, "CHANGE", 0, self.widget, xp.WidgetClass_Button)
        self.top = bottom - self.MARGIN * 2

        self.add_info_line()
        self.reload_button = self.add_button('RELOAD', align='right')
        self.top -= self.cr()
        self.add_content_widget(title='OFP info:')
        self.setup_widget(pilot_id)

    def setup_widget(self, pilot_id: int | None = None) -> None:
        if pilot_id:
            xp.hideWidget(self.pilot_id_input)
            xp.hideWidget(self.save_button)
            xp.setWidgetDescriptor(self.pilot_id_caption, f"{pilot_id}")
            xp.showWidget(self.pilot_id_caption)
            xp.showWidget(self.edit_button)
        else:
            xp.hideWidget(self.pilot_id_caption)
            xp.hideWidget(self.edit_button)
            xp.showWidget(self.pilot_id_input)
            xp.showWidget(self.save_button)
            xp.setKeyboardFocus(self.pilot_id_input)

    def set_reload_visible(self, visible: bool) -> None:
        (xp.showWidget if visible else xp.hideWidget)(self.reload_button)


class AtisWindow(FloatingWidget):
    """D-ATIS: ORIG / DEST buttons, info line, text"""

    def __init__(self, x: int, y: int) -> None:
        super().__init__("D-ATIS widget", x, y, width=ATIS_WIDTH)

        # Buttons sub window
        self.add_subwindow(lines=1)
        _, top, _, bottom = self.get_subwindow_margins(lines=1)
        self.top = top
        self.dep_button = self.add_button("ORIG", subwindow=True)
        self.arr_button = self.add_button("DEST", subwindow=True, align='right')
        self.top = bottom - self.MARGIN

        self.add_info_line()
        self.add_content_widget()

    def set_buttons_visible(self, visible: bool) -> None:
        for button in (self.dep_button, self.arr_button):
            (xp.showWidget if visible else xp.hideWidget)(button)
