"""SID / STAR extraction from the SimBrief route, and their insertion in the fms file"""

import random

import pytest

import expected
from PI_SimBrief2Zibo.scripts.simbrief import extract_dep_arr, insert_dep_arr

ROUTE = 'GIGI1F GIGIR KEMIV BELGU BELG3M'

CASES = [
    # id, route, dep runway, arr runway, departure, arrival
    ('saved ofp route', ROUTE, '24', '19R', expected.DEPARTURE, expected.ARRIVAL),
    ('lido ofp route', 'GIGI1F GIGIR KEMIV BELGU BELG3L', '24', '01L', expected.DEPARTURE, expected.ARRIVAL_LIDO),
    ('no runways in the ofp', ROUTE, None, None, ['SID GIGI1F', 'SIDTRANS GIGIR'], ['STAR BELG3M', 'STARTRANS BELGU']),
    ('empty runways', ROUTE, '', '', ['SID GIGI1F', 'SIDTRANS GIGIR'], ['STAR BELG3M', 'STARTRANS BELGU']),
    ('klm DEFRTE: icao with runway, approach', 'ENAL/24 GIGIR1F GIGIR DCT KEMIV DCT BELGU BELGU3M ENGM/19R', '24', '19R',
     ['DEPRWY RW24', 'SID GIGIR1F', 'SIDTRANS GIGIR'], ['DESRWY RW19R', 'STAR BELGU3M', 'STARTRANS BELGU', 'APP 19R']),
    ('dotted SID.TRANS and STAR.TRANS', 'ENAL SID1A.TRN DCT ABC DCT DEF DCT STAR1B.TRN ENGM', None, None,
     ['SID SID1A', 'SIDTRANS TRN'], ['STAR STAR1B', 'STARTRANS TRN']),
    ('star recognised by the runway suffix', 'ENAL KOKOS DCT A DCT B KOKOS36L ENGM', '24', '36L',
     ['DEPRWY RW24'], ['DESRWY RW36L', 'STAR KOKOS36L', 'STARTRANS B']),
    ('direct route, no procedures', 'ABC DCT DEF', '24', '19R', ['DEPRWY RW24'], ['DESRWY RW19R']),
    ('only the airports', 'ENAL ENGM', '24', '19R', ['DEPRWY RW24'], ['DESRWY RW19R']),
    ('empty route', '', '24', '19R', [], []),
    ('route with extra blanks', '  GIGI1F   GIGIR KEMIV  BELGU BELG3M ', '24', '19R', expected.DEPARTURE, expected.ARRIVAL),
]


@pytest.mark.parametrize('route, dep_rwy, arr_rwy, departure, arrival', [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_extract_dep_arr(route, dep_rwy, arr_rwy, departure, arrival):
    assert extract_dep_arr('ENAL', 'ENGM', route, dep_rwy, arr_rwy) == (departure, arrival)


@pytest.mark.xfail(strict=True, reason="hypothetical: needs a route typed with DCT in the SimBrief planner "
                                       "(api_params/route echoes it); not seen in any saved OFP yet")
def test_dct_is_not_a_transition():
    departure, arrival = extract_dep_arr('ENAL', 'ENGM', 'SID1A DCT ABC DCT DEF DCT STAR2B', None, None)
    assert departure == ['SID SID1A']
    assert arrival == ['STAR STAR2B']


@pytest.mark.parametrize('route', [
    'A.B.C D.E.F', 'A/B/C D/E/F', 'ENGM/', 'ENAL/', '././.', 'ENAL', 'ENGM', 'X', 'ENAL.A ENGM.B',
])
def test_odd_routes_never_raise(route):
    departure, arrival = extract_dep_arr('ENAL', 'ENGM', route, None, '19R')
    assert isinstance(departure, list) and isinstance(arrival, list)


def test_random_routes_never_raise():
    tokens = ['DCT', 'UN872', 'ABC', 'XYZ12', 'ROM1A', 'M10', 'N0450F360', 'SID.TRANS', 'A.B.C', 'ENGM/19R', 'ENGM/', 'ENAL/24',
              'ENAL', 'ENGM', '36L', 'AB1', 'AB', '/', '.']
    rng = random.Random(2026)
    for _ in range(5000):
        route = ' '.join(rng.choice(tokens) for _ in range(rng.randint(0, 9)))
        extract_dep_arr('ENAL', 'ENGM', route, rng.choice(['24', None, '']), rng.choice(['19R', None, '']))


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
