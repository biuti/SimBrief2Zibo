"""SID / STAR for the fms file: taken from the OFP, then inserted in the file"""

import xml.etree.ElementTree as ET

import pytest

import expected
from PI_SimBrief2Zibo.scripts.simbrief import extract_dep_arr, insert_dep_arr


def ofp(dep_rwy='', arr_rwy='', sid='', sid_trans='', star='', star_trans='', route='') -> ET.Element:
    return ET.fromstring(
        f"<OFP><origin><plan_rwy>{dep_rwy}</plan_rwy></origin><destination><plan_rwy>{arr_rwy}</plan_rwy></destination>"
        f"<general><sid_ident>{sid}</sid_ident><sid_trans>{sid_trans}</sid_trans>"
        f"<star_ident>{star}</star_ident><star_trans>{star_trans}</star_trans></general>"
        f"<api_params><route>{route}</route></api_params></OFP>")


@pytest.mark.parametrize('name', expected.LAYOUTS)
def test_saved_ofps(name, ofp_root):
    arrival = expected.ARRIVAL_LIDO if name == 'lido' else expected.ARRIVAL
    assert extract_dep_arr(ofp_root(name)) == (expected.DEPARTURE, arrival)


@pytest.mark.parametrize('name', expected.LAYOUTS)
def test_simbrief_says_these_flights_have_no_transitions(name, ofp_root):
    root = ofp_root(name)
    assert root.findtext('general/sid_trans') == '' and root.findtext('general/star_trans') == ''
    assert not any('TRANS' in line for line in sum(extract_dep_arr(root), []))


def test_the_route_starts_with_the_transition_not_the_sid():
    """LIMC -> LIEA: the route begins with ROB6Q, the SID transition. The SID is SRN6L (reported by a user)"""
    root = ofp('35R', '02', sid='SRN6L', sid_trans='ROB6Q', star='MINK1Y', route='ROB6Q ROBAS TINKU ROMPO L5 MINKA MINK1Y')
    assert extract_dep_arr(root) == (['DEPRWY RW35R', 'SID SRN6L', 'SIDTRANS ROB6Q'], ['DESRWY RW02', 'STAR MINK1Y'])


@pytest.mark.parametrize('route', [
    'GIGI1F GIGIR KEMIV BELGU BELG3M',
    'GIGI1F GIGIR DCT KEMIV DCT BELGU BELG3M',  # typed with DCT: SimBrief keeps it in api_params/route
    '', 'DCT', 'A.B.C D/E/F ..', 'ENAL/24 GIGI1F ENGM/19R',
])
def test_the_route_text_does_not_matter(route, ofp_root):
    root = ofp_root('lido')
    root.find('api_params/route').text = route
    assert extract_dep_arr(root) == (expected.DEPARTURE, expected.ARRIVAL_LIDO)


@pytest.mark.parametrize('fields, departure, arrival', [
    (dict(dep_rwy='24', arr_rwy='19R', sid='A1B', sid_trans='X', star='C2D', star_trans='Y'),
     ['DEPRWY RW24', 'SID A1B', 'SIDTRANS X'], ['DESRWY RW19R', 'STAR C2D', 'STARTRANS Y']),
    (dict(dep_rwy='24', arr_rwy='19R'), ['DEPRWY RW24'], ['DESRWY RW19R']),  # no SID, no STAR
    (dict(sid='A1B', star='C2D'), ['SID A1B'], ['STAR C2D']),  # no runways
    (dict(), [], []),
    (dict(sid_trans='X', star_trans='Y'), [], []),  # a transition means nothing without its procedure
    (dict(dep_rwy=' 24 ', sid=' A1B ', sid_trans=' X '), ['DEPRWY RW24', 'SID A1B', 'SIDTRANS X'], []),  # stripped
])
def test_what_is_in_the_ofp_is_what_goes_in_the_file(fields, departure, arrival):
    assert extract_dep_arr(ofp(**fields)) == (departure, arrival)


@pytest.mark.parametrize('xml', ['<OFP/>', '<OFP><general/></OFP>', '<OFP><origin/><destination/><general><sid_ident/></general></OFP>'])
def test_an_ofp_without_those_fields_gives_nothing_and_does_not_raise(xml):
    assert extract_dep_arr(ET.fromstring(xml)) == ([], [])


# ---- fms file ---------------------------------------------------------------------------------------------

FMS = expected.FMS.format(origin='ENAL', destination='ENGM')


@pytest.fixture
def fms(tmp_path):
    file = tmp_path / 'ENALENGM.fms'
    file.write_text(FMS, encoding='utf-8')
    return file


def test_lines_go_right_after_adep_and_ades(fms):
    insert_dep_arr(fms, ['DEPRWY RW24', 'SID GIGI1F'], ['DESRWY RW19R', 'STAR BELG3M'])
    lines = fms.read_text(encoding='utf-8').splitlines()
    assert lines[lines.index('ADEP ENAL') + 1:][:2] == ['DEPRWY RW24', 'SID GIGI1F']
    assert lines[lines.index('ADES ENGM') + 1:][:2] == ['DESRWY RW19R', 'STAR BELG3M']
    # nothing else moved
    assert [l for l in lines if l not in ('DEPRWY RW24', 'SID GIGI1F', 'DESRWY RW19R', 'STAR BELG3M')] == FMS.splitlines()


def test_only_departure(fms):
    insert_dep_arr(fms, ['SID A'], [])
    lines = fms.read_text(encoding='utf-8').splitlines()
    assert lines[lines.index('ADEP ENAL') + 1] == 'SID A' and lines[lines.index('ADES ENGM') - 1] == 'SID A'


def test_only_arrival(fms):
    insert_dep_arr(fms, [], ['STAR B'])
    lines = fms.read_text(encoding='utf-8').splitlines()
    assert lines[lines.index('ADES ENGM') + 1] == 'STAR B'
    assert lines.index('ADES ENGM') == lines.index('ADEP ENAL') + 1


def test_nothing_to_insert_leaves_the_file_as_it_is(fms):
    insert_dep_arr(fms, [], [])
    assert fms.read_text(encoding='utf-8') == FMS


def test_missing_adep_is_logged_and_the_arrival_is_still_inserted(fms, xp):
    fms.write_text(FMS.replace('ADEP ENAL\n', ''), encoding='utf-8')
    insert_dep_arr(fms, ['SID A'], ['STAR B'])
    text = fms.read_text(encoding='utf-8')
    assert 'SID A' not in text and 'STAR B' in text
    assert any('ADEP line not found' in m for m in xp.logged)


def test_header_on_the_last_line_without_newline(tmp_path):
    file = tmp_path / 'x.fms'
    file.write_text('I\nADES ENGM', encoding='utf-8')
    insert_dep_arr(file, [], ['STAR B'])
    assert file.read_text(encoding='utf-8') == 'I\nADES ENGM\nSTAR B\n'
