"""A small stateful fake of X-Plane's ``xp`` module (XPPython3) and of the XPPython3.utils
helpers the plugin imports.

It is not a mock: widgets, windows, menus, flight loops, commands and datarefs keep their state,
so tests can check what a user would see (descriptors, visibility ...).

``install()`` registers the fake modules in ``sys.modules``: do it before the plugin is imported.
``reset()`` gives every test a clean simulator.
"""

import sys
import types
from dataclasses import dataclass, field
from itertools import count

VERSION = '4.8.0'
CHAR_WIDTH = 6  # pixels per character, for measureString
FONT_HEIGHT = 12

# ---- constants: any CapitalisedName is a stable, unique int --------------------------------------

_constants: dict[str, int] = {}


def __getattr__(name: str):
    if name[:1].isupper():
        return _constants.setdefault(name, 1000 + len(_constants))
    raise AttributeError(name)


# ---- state -------------------------------------------------------------------------------------------


@dataclass
class Widget:
    id: int
    rect: tuple[int, int, int, int]
    visible: bool
    descriptor: str
    is_root: bool
    container: int
    cls: int
    properties: dict = field(default_factory=dict)


@dataclass
class Window:
    id: int
    visible: bool = True
    popped_out: bool = False
    title: str = ''


@dataclass
class FlightLoop:
    callback: object
    interval: float | None = None


class DataRef:
    def __init__(self, value):
        self.value = value


widgets: dict[int, Widget] = {}
windows: dict[int, Window] = {}
widget_callbacks: dict[int, object] = {}
menus: dict[int, dict] = {}
loops: dict[int, FlightLoop] = {}
commands: dict[str, object] = {}
datarefs: dict[str, DataRef] = {}
logged: list[str] = []
features: dict[str, int] = {}
keyboard_focus: list[int] = []

system_path = ''
prefs_path = ''
aircraft = ('Cessna_172SP.acf', '/X-Plane/Aircraft/Laminar Research/Cessna 172SP/Cessna_172SP.acf')

_ids = count(1)
_widget_window: dict[int, int] = {}


def reset() -> None:
    global _ids, aircraft
    for container in (widgets, windows, widget_callbacks, menus, loops, commands, datarefs, features, _widget_window):
        container.clear()
    logged.clear()
    keyboard_focus.clear()
    _ids = count(1)
    aircraft = ('Cessna_172SP.acf', '/X-Plane/Aircraft/Laminar Research/Cessna 172SP/Cessna_172SP.acf')
    datarefs['sim/flightmodel2/gear/on_ground'] = DataRef([1, 1, 1] + [0] * 13)
    datarefs['sim/flightmodel2/engines/engine_is_burning_fuel'] = DataRef([0] * 16)


# ---- helpers for the tests ------------------------------------------------------------------------------


def set_paths(system: str, prefs: str) -> None:
    global system_path, prefs_path
    system_path, prefs_path = system, prefs


def set_aircraft(path: str) -> None:
    global aircraft
    aircraft = (path.rsplit('/', 1)[-1], path)


def set_ground(on_ground: bool) -> None:
    datarefs['sim/flightmodel2/gear/on_ground'].value = [1, 1, 1] + [0] * 13 if on_ground else [0] * 16


def set_engines(running: bool) -> None:
    datarefs['sim/flightmodel2/engines/engine_is_burning_fuel'].value = [1, 1] + [0] * 14 if running else [0] * 16


def send_widget_message(widget: int, message, param1=0, param2=0):
    """What X-Plane does: call the widget callback registered by the plugin"""
    return widget_callbacks[widget](message, widget, param1, param2)


def widget_with(descriptor: str) -> list[Widget]:
    return [w for w in widgets.values() if w.descriptor == descriptor]


# ---- xp API used by the plugin --------------------------------------------------------------------------


def log(message: str) -> None:
    logged.append(message)


def getSystemPath() -> str:
    return system_path


def getPrefsPath() -> str:
    return prefs_path


def getNthAircraftModel(index: int) -> tuple[str, str]:
    return aircraft


def enableFeature(name: str, enable: int = 1) -> None:
    features[name] = enable


def getFontDimensions(font) -> tuple[int, int, int]:
    return CHAR_WIDTH, FONT_HEIGHT, 0


def measureString(font, string: str) -> float:
    return len(string) * CHAR_WIDTH


# menus


def createMenu(name, parentMenu=None, parentItem=0, handler=None, refCon=None) -> int:
    menu_id = next(_ids)
    menus[menu_id] = {'name': name, 'handler': handler, 'items': []}
    return menu_id


def appendMenuItem(menu, name, refCon=None) -> int:
    menus[menu]['items'].append((name, refCon))
    return len(menus[menu]['items']) - 1


def destroyMenu(menu) -> None:
    menus.pop(menu, None)


# flight loops


def createFlightLoop(callback, phase=None, *args, **kwargs) -> int:
    loop_id = next(_ids)
    loops[loop_id] = FlightLoop(callback)
    return loop_id


def scheduleFlightLoop(loop_id, interval=None, relativeToNow=1) -> None:
    loops[loop_id].interval = interval


def destroyFlightLoop(loop_id) -> None:
    loops.pop(loop_id)


# widgets


def createWidget(left, top, right, bottom, visible, descriptor, isRoot, container, widgetClass) -> int:
    widget_id = next(_ids)
    widgets[widget_id] = Widget(widget_id, (left, top, right, bottom), bool(visible), descriptor, bool(isRoot), container, widgetClass)
    if isRoot:
        window_id = next(_ids)
        windows[window_id] = Window(window_id, visible=bool(visible), title=descriptor)
        _widget_window[widget_id] = window_id
    return widget_id


def destroyWidget(widget, destroyChildren=0) -> None:
    doomed = [widget, *(w.id for w in widgets.values() if w.container == widget)] if destroyChildren else [widget]
    for w in doomed:
        widgets.pop(w, None)
        widget_callbacks.pop(w, None)
        windows.pop(_widget_window.pop(w, None), None)


def addWidgetCallback(widget, callback) -> None:
    widget_callbacks[widget] = callback


def setWidgetProperty(widget, prop, value) -> None:
    widgets[widget].properties[prop] = value


def getWidgetProperty(widget, prop, exists=None):
    return widgets[widget].properties.get(prop)


def getWidgetDescriptor(widget) -> str:
    return widgets[widget].descriptor


def setWidgetDescriptor(widget, descriptor) -> None:
    widgets[widget].descriptor = descriptor


def isWidgetVisible(widget) -> bool:
    return widgets[widget].visible


def showWidget(widget) -> None:
    widgets[widget].visible = True


def hideWidget(widget) -> None:
    widgets[widget].visible = False


def setKeyboardFocus(widget) -> int:
    keyboard_focus.append(widget)
    return widget


# windows


def getWidgetUnderlyingWindow(widget) -> int:
    return _widget_window[widget]


def setWindowTitle(window, title) -> None:
    windows[window].title = title


def getWindowIsVisible(window) -> bool:
    return windows[window].visible


def setWindowIsVisible(window, visible) -> None:
    windows[window].visible = bool(visible)


def windowIsPoppedOut(window) -> bool:
    return windows[window].popped_out


def setWindowPositioningMode(window, mode, monitorIndex=-1) -> None:
    windows[window].popped_out = mode == __getattr__('WindowPopOut')


# ---- XPPython3.utils ----------------------------------------------------------------------------------------


def create_command(name, description, callback):
    commands[name] = callback
    return types.SimpleNamespace(name=name, description=description, callback=callback)


def find_dataref(name):
    return datarefs.setdefault(name, DataRef([0] * 16))


def install() -> types.ModuleType:
    """Register this module as ``xp`` and the XPPython3.utils helpers in sys.modules"""
    this = sys.modules[__name__]
    sys.modules['xp'] = this
    package = types.ModuleType('XPPython3')
    utils = types.ModuleType('XPPython3.utils')
    utils_commands = types.ModuleType('XPPython3.utils.commands')
    utils_commands.create_command = create_command
    utils_datarefs = types.ModuleType('XPPython3.utils.datarefs')
    utils_datarefs.find_dataref = find_dataref
    package.utils = utils
    utils.commands, utils.datarefs = utils_commands, utils_datarefs
    sys.modules.update({
        'XPPython3': package,
        'XPPython3.utils': utils,
        'XPPython3.utils.commands': utils_commands,
        'XPPython3.utils.datarefs': utils_datarefs,
    })
    return this
