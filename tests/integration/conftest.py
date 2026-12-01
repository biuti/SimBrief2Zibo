"""Fixtures for tests that run several pieces together:
a fake SimBrief / atis.guru on the mocked network, and a plugin whose workers run synchronously."""

from concurrent.futures import Future

import pytest
import requests

import expected
from fakes.http import response

ZIBO = '/X-Plane 12/Aircraft/Laminar Research/B737-800X/b738.acf'
LEVELUP = '/X-Plane 12/Aircraft/Extra Aircraft/LevelUp 737NG/B738.acf'
CESSNA = '/X-Plane 12/Aircraft/Laminar Research/Cessna 172SP/Cessna_172SP.acf'


class FakeWeb:
    """Replaces requests.get: SimBrief (OFP, fms, pdf) and the D-ATIS sites"""

    def __init__(self):
        self.ofp: str | None = None
        self.ofp_status = 200
        self.ofp_body = ''  # what SimBrief answers when ofp_status is not 200
        self.fms_status = 200
        self.pdf_status = 200
        self.atis_html: str | None = None
        self.atis_status = 200
        self.error: Exception | None = None  # raised by every request
        self.calls: list[str] = []

    def __call__(self, url, **kwargs):
        self.calls.append(url)
        if self.error:
            raise self.error
        if 'xml.fetcher.php' in url:
            return response(self.ofp if self.ofp_status == 200 else self.ofp_body, self.ofp_status)
        if url.endswith('.fms'):
            name = url.rsplit('/', 1)[-1]  # ENALENGM_XPE_1795685898.fms
            return response(expected.FMS.format(origin=name[:4], destination=name[4:8]), self.fms_status)
        if url.endswith('.pdf'):
            return response(b'%PDF-1.4 fake', self.pdf_status)
        if any(site in url for site in ('atis.guru', 'atis.rudicloud.com', 'atis.report')):
            return response(self.atis_html or '', self.atis_status)
        raise AssertionError(f"unexpected url {url}")

    def count(self, part: str) -> int:
        return sum(part in url for url in self.calls)


@pytest.fixture
def web(monkeypatch, ofp_text):
    fake = FakeWeb()
    fake.ofp = ofp_text('lido')
    monkeypatch.setattr(requests, 'get', fake)
    return fake


class SyncExecutor:
    """Runs the job at once: a loop that starts a query finds the answer ready on the next one"""

    def submit(self, fn, *args, **kwargs):
        future = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except BaseException as e:  # noqa: BLE001 - the future carries it, like a real worker
            future.set_exception(e)
        return future

    def shutdown(self, wait=True, *, cancel_futures=False):
        pass


class ManualExecutor:
    """Jobs wait until the test says so: to see what the plugin does while a query is running"""

    def __init__(self):
        self.pending: list[tuple[Future, tuple]] = []

    def submit(self, fn, *args, **kwargs):
        future = Future()
        self.pending.append((future, (fn, args, kwargs)))
        return future

    def run_pending(self):
        pending, self.pending = self.pending, []
        for future, (fn, args, kwargs) in pending:
            try:
                future.set_result(fn(*args, **kwargs))
            except BaseException as e:  # noqa: BLE001
                future.set_exception(e)

    def shutdown(self, wait=True, *, cancel_futures=False):
        pass


@pytest.fixture
def make_plugin(xp, web):
    """Builds a plugin on the fake X-Plane, workers run synchronously"""
    import PI_SimBrief2Zibo.PI_SimBrief2Zibo as pi

    def make(*, pilot_id=None, aircraft=ZIBO):
        xp.set_aircraft(aircraft)
        plugin = pi.PythonInterface()
        plugin.executor.shutdown(wait=False)
        plugin.executor = SyncExecutor()
        if pilot_id:
            plugin.pilot_id = pilot_id
        return plugin

    return make


@pytest.fixture
def plugin(make_plugin):
    """A plugin in a Zibo, at the gate, with a pilot ID"""
    return make_plugin(pilot_id=462802)


def loop(plugin):
    """One flight loop of X-Plane"""
    return plugin.loop_callback(0, 0, 0, None)
