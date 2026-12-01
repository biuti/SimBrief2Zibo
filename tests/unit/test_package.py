"""scripts/__init__.py: version, xp resolution, logger"""

import re
import subprocess
import sys
from pathlib import Path

import PI_SimBrief2Zibo.scripts as scripts
from fakes import xp as fake_xp

ROOT = Path(__file__).resolve().parents[2]


def test_version_comes_from_version_txt():
    assert scripts.__version__ == (ROOT / 'PI_SimBrief2Zibo' / 'version.txt').read_text(encoding='utf-8').strip()


def test_version_format():
    # 2.4, 2.4.1, 2.4-beta.1, 2.4-alpha.12 ...
    assert re.fullmatch(r'\d+\.\d+(\.\d+)?(-(alpha|beta)\.\d+)?', scripts.__version__)


def test_load_version_strips_whitespace(tmp_path, monkeypatch):
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'version.txt').write_text(' 9.9-beta.3 \n', encoding='utf-8')
    monkeypatch.setattr(scripts, '__file__', str(tmp_path / 'scripts' / '__init__.py'))
    assert scripts.load_version() == '9.9-beta.3'


def test_load_version_without_file_is_unknown_and_says_so(tmp_path, monkeypatch, capsys):
    (tmp_path / 'scripts').mkdir()
    monkeypatch.setattr(scripts, '__file__', str(tmp_path / 'scripts' / '__init__.py'))
    assert scripts.load_version() == 'unknown'
    assert 'Unable to load plugin version' in capsys.readouterr().out


def test_xp_helpers_are_resolved_once_in_the_package():
    assert scripts.xp is fake_xp
    assert scripts.create_command is fake_xp.create_command
    assert scripts.find_dataref is fake_xp.find_dataref


def test_logger_is_verbose_only_on_alpha_and_beta():
    from PI_SimBrief2Zibo.scripts import logger
    assert logger.DEBUG == any(tag in scripts.__version__.lower() for tag in ('alpha', 'beta'))


def test_the_package_imports_outside_x_plane():
    """No xp, no XPPython3: xp and the helpers are None, logging goes to stderr (what a plain python sees)"""
    code = "import PI_SimBrief2Zibo.scripts as s; print(s.xp, s.create_command, s.find_dataref, s.__version__)"
    done = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, check=True)
    version = (ROOT / 'PI_SimBrief2Zibo' / 'version.txt').read_text(encoding='utf-8').strip()
    assert done.stdout.split() == ['None', 'None', 'None', version]
    assert 'logging to stderr' in done.stderr or 'alpha' not in version and 'beta' not in version
