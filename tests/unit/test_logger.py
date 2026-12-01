"""scripts/logger.py (the NOAAWeather logger, name changed)"""

import logging
from types import SimpleNamespace

import pytest

from PI_SimBrief2Zibo.scripts import log, logger


@pytest.fixture(autouse=True)
def fresh_logger(monkeypatch, xp):
    """A new Throttle for every test, and verbose logging whatever the version"""
    monkeypatch.setattr(logger, 'DEBUG', True)
    logger.setup()
    xp.logged.clear()  # setup() logs where it logs to
    yield
    monkeypatch.undo()
    logger.setup()


def emit_error(message='boom'):
    log.error(message)  # a single call site: the throttle key includes file and line


def test_setup_is_idempotent():
    logger.setup()
    logger.setup()
    assert len(log.handlers) == 1


def test_levels_have_their_marker(xp):
    log.debug("d")
    log.info("i")
    log.warning("w")
    log.error("e")
    assert xp.logged == ["[test_logger] * d", "[test_logger] i", "[test_logger] ** w", "[test_logger] *** e"]


def test_debug_is_silent_in_a_release(xp, monkeypatch):
    monkeypatch.setattr(logger, 'DEBUG', False)
    logger.setup()
    assert log.level == logging.INFO
    log.debug("hidden")
    log.info("shown")
    assert xp.logged == ["[test_logger] shown"]


def test_identical_errors_are_muted_inside_the_window(xp, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(logger, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    emit_error()
    clock[0] += 10
    emit_error()
    clock[0] += 10
    emit_error()
    assert xp.logged == ["[test_logger] *** boom"]

    clock[0] += logger.THROTTLE_SECONDS  # window over: the next one says how many were muted
    emit_error()
    assert xp.logged[-1] == "[test_logger] *** boom (2 more identical messages muted)"


def test_different_errors_are_not_muted(xp):
    emit_error('one')
    emit_error('two')
    assert [m for m in xp.logged if '***' in m] == ["[test_logger] *** one", "[test_logger] *** two"]


def test_info_and_debug_are_never_muted(xp):
    for _ in range(3):
        log.info("same")
        log.debug("same")
    assert len(xp.logged) == 6


def test_exception_has_the_traceback(xp):
    try:
        raise ValueError("bad value")
    except ValueError:
        log.exception("it failed")
    message = xp.logged[-1]
    assert "it failed" in message and "Traceback" in message and "ValueError: bad value" in message


def test_outside_x_plane_logs_go_to_stderr(monkeypatch, capsys):
    monkeypatch.setattr(logger, 'xp', None)
    log.error("no simulator")
    assert "no simulator" in capsys.readouterr().err


def test_a_flood_of_different_errors_keeps_the_throttle_small(xp):
    for n in range(300):
        log.error("error number %d", n)
    assert len([m for m in xp.logged if '***' in m]) == 300  # all different: none muted
    xp.logged.clear()
    log.error("error number %d", 0)  # the cache was cleared when it grew too big: shown again
    assert len(xp.logged) == 1


def test_a_failing_sink_does_not_break_the_plugin(monkeypatch, capsys):
    def broken(message):
        raise OSError('log is gone')
    monkeypatch.setattr(logger.xp, 'log', broken)
    log.error("this must not raise")  # logging's own error handling prints to stderr
    assert 'Logging error' in capsys.readouterr().err
