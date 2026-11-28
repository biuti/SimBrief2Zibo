"""Simulator state read through datarefs."""

from . import find_dataref


class Dref:

    def __init__(self) -> None:
        self._on_ground = find_dataref('sim/flightmodel2/gear/on_ground')  # array(16): 0 in air, 1 on ground
        self._burning_fuel = find_dataref('sim/flightmodel2/engines/engine_is_burning_fuel')  # array(16)

    @staticmethod
    def _read(ref) -> list[int]:
        try:
            return ref.value
        except SystemError:  # dataref no longer valid (aircraft change)
            return []

    @property
    def on_ground(self) -> bool:
        return any(self._read(self._on_ground))

    @property
    def engines_started(self) -> bool:
        return any(self._read(self._burning_fuel))

    @property
    def at_gate(self) -> bool:
        return self.on_ground and not self.engines_started
