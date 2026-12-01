"""b738x.xml: plan_html text and the atomic write"""

import xml.etree.ElementTree as ET

import pytest

from PI_SimBrief2Zibo.scripts.simbrief import UPLINK_FILENAME, build_plan_html, write_xml

WINDS = [('350', '232/038', '-62'), ('310', '233/034', '-54')]
METAR = 'ENGM 281150Z 03005KT 9999 FEW040 12/04 Q1021'


def test_the_blocks_are_in_the_order_zibo_reads_them():
    html = build_plan_html(-7, WINDS, METAR, 'ENGM')
    markers = ['[ OFP ]', 'AVG ISA', 'WIND INFORMATION', 'DESCENT\n', '350 232/038 -62', 'Airport WX List', 'Destination:\nENGM\n', '\nSA  ']
    positions = [html.index(m) for m in markers]
    assert positions == sorted(positions)


@pytest.mark.parametrize('isa, text', [(-7, 'M007'), (3, 'P003'), (0, 'P000'), (-12, 'M012'), (15, 'P015')])
def test_isa_deviation(isa, text):
    assert f'AVG ISA       {text}\n\n' in build_plan_html(isa, WINDS, METAR, 'ENGM')


def test_winds_one_per_line():
    html = build_plan_html(0, WINDS, METAR, 'ENGM')
    assert 'DESCENT\n350 232/038 -62\n310 233/034 -54\n\n' in html


def test_blank_winds_are_blank_lines():
    html = build_plan_html(0, [('', '', '')] * 5, METAR, 'ENGM')
    assert 'DESCENT\n  \n  \n  \n  \n  \n\n' in html


def test_metar_loses_its_icao_and_the_z_of_the_date_group():
    html = build_plan_html(0, WINDS, METAR, 'ENGM')
    assert html.endswith('Destination:\nENGM\nSA  281150  03005KT 9999 FEW040 12/04 Q1021\n')


@pytest.mark.parametrize('metar', ['', 'ENGM'])
def test_missing_metar_does_not_break_the_uplink(metar):
    assert build_plan_html(0, WINDS, metar, 'ENGM').endswith('Destination:\nENGM\nSA  \n')


# ---- write_xml ------------------------------------------------------------------------------------------------

@pytest.fixture
def folder(tmp_path):
    (tmp_path / 'plans').mkdir()
    return tmp_path / 'plans'


def test_write_xml_creates_the_uplink_file(folder):
    root = ET.fromstring('<OFP><text><plan_html>é &amp; ü</plan_html></text></OFP>')
    target = write_xml(root, folder)
    assert target == folder / 'b738x.xml' and UPLINK_FILENAME == 'b738x'
    assert target.read_bytes().startswith(b"<?xml version='1.0' encoding='utf-8'?>")
    assert ET.parse(target).getroot().findtext('text/plan_html') == 'é & ü'


def test_write_xml_replaces_the_old_file_and_leaves_no_temp_file(folder):
    (folder / 'b738x.xml').write_text('old', encoding='utf-8')
    write_xml(ET.fromstring('<OFP>new</OFP>'), folder)
    assert ET.parse(folder / 'b738x.xml').getroot().text == 'new'
    assert sorted(p.name for p in folder.iterdir()) == ['b738x.xml']


def test_write_xml_custom_name(folder):
    assert write_xml(ET.fromstring('<OFP/>'), folder, 'other').name == 'other.xml'


def test_write_xml_into_a_missing_folder_raises_oserror(tmp_path):
    with pytest.raises(OSError):
        write_xml(ET.fromstring('<OFP/>'), tmp_path / 'nope')
