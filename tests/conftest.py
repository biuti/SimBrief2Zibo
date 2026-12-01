"""Shared fixtures.

The fake ``xp`` has to be in sys.modules before the plugin is imported, so it is installed
here, at collection time. Every test then gets a clean simulator and an empty X-Plane folder.
"""

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import requests

from fakes import xp as fake_xp

fake_xp.install()

DATA = Path(__file__).resolve().parent / 'data'


@pytest.fixture(autouse=True)
def xp(tmp_path):
    """The fake X-Plane: clean state, system / prefs paths inside tmp_path"""
    fake_xp.reset()
    system = tmp_path / 'X-Plane'
    prefs = system / 'Output' / 'preferences'
    prefs.mkdir(parents=True)
    (system / 'Output' / 'FMS plans').mkdir()
    fake_xp.set_paths(str(system), str(prefs / 'X-Plane.prf'))
    return fake_xp


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never reach the network: a test that needs it installs the `server` fixture"""
    def forbidden(url, **kwargs):
        raise AssertionError(f"network access in a test: {url}")
    monkeypatch.setattr(requests, 'get', forbidden)


@pytest.fixture
def plans(xp) -> Path:
    """X-Plane 'FMS plans' folder"""
    return Path(xp.system_path) / 'Output' / 'FMS plans'


@pytest.fixture
def prefs(xp) -> Path:
    return Path(xp.prefs_path).parent


@pytest.fixture
def avitab(xp) -> Path:
    """AviTab plugin folder: the path only, it does not exist (no AviTab installed)"""
    return Path(xp.system_path) / 'Resources' / 'plugins' / 'AviTab'


@pytest.fixture
def avitab_dir(avitab) -> Path:
    """AviTab installed"""
    avitab.mkdir(parents=True)
    return avitab


@pytest.fixture
def ofp_text():
    """ofp_text('lido') -> the SimBrief OFP xml saved in tests/data/ofp"""
    return lambda name: (DATA / 'ofp' / f'{name}.xml').read_text(encoding='utf-8')


@pytest.fixture
def ofp_root(ofp_text):
    return lambda name: ET.fromstring(ofp_text(name))


@pytest.fixture
def atis_html():
    """atis_html('dep-arr-eu') -> a raw atis.guru page saved in tests/data/atis"""
    return lambda name: (DATA / 'atis' / f'{name}.html').read_text(encoding='utf-8')
