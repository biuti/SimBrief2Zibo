"""SimBrief internals that need no network: shrink_xml, 400 answers, airports, ISA, flight info"""

import xml.etree.ElementTree as ET

import pytest

import expected
from PI_SimBrief2Zibo.scripts.simbrief import (
    FetchError, FlightInfo, OfpError, OfpRefused, OfpResult, SimBrief, shrink_xml, weight_transform,
)

NAMES = list(expected.LAYOUTS)


# ---- shrink_xml -----------------------------------------------------------------------------------------

def test_shrink_drops_what_the_aircraft_does_not_use(ofp_root):
    root = ofp_root('lido')
    before = {c.tag for c in root}
    assert {'weather', 'notams', 'crew', 'map_data', 'images', 'links'} <= before
    shrink_xml(root)
    after = {c.tag for c in root}
    assert not after & {'weather', 'notams', 'crew', 'map_data', 'images', 'links', 'times', 'tracks', 'sigmets', 'files'}


@pytest.mark.parametrize('name', NAMES)
def test_shrink_keeps_what_the_plugin_reads(name, ofp_root):
    root = shrink_xml(ofp_root(name))
    for path in ('params/request_id', 'params/ofp_layout', 'params/units', 'origin/icao_code', 'origin/plan_rwy',
                 'destination/icao_code', 'destination/plan_rwy', 'destination/metar', 'atc/callsign',
                 'weights/pax_count_actual', 'weights/est_zfw', 'text/plan_html', 'api_params/route',
                 'fms_downloads/directory', 'fms_downloads/xpe/link', 'fms_downloads/pdf/link', 'general/avg_temp_dev'):
        assert root.findtext(path) is not None, path
    assert root.findall('navlog/fix')


def test_shrink_drops_taf_and_notam_of_every_airport(ofp_root):
    root = shrink_xml(ofp_root('aal'))
    for airport in ('origin', 'destination', 'alternate'):
        assert [c.tag for c in root.find(airport) if c.tag in ('taf', 'notam')] == []
    assert root.findtext('destination/metar')  # the metar stays: it goes in the uplink


def test_shrink_handles_several_alternates_and_text_only_elements():
    root = ET.fromstring('<OFP><alternate><taf>t</taf><icao_code>A</icao_code></alternate>'
                         '<alternate><notam/><icao_code>B</icao_code></alternate><weather/></OFP>')
    shrink_xml(root)
    assert [[c.tag for c in a] for a in root.findall('alternate')] == [['icao_code'], ['icao_code']]
    assert root.find('weather') is None


# ---- 400 answers -----------------------------------------------------------------------------------------

def error_400(body):
    return SimBrief._answer_400(FetchError('400 - Bad Request', status=400, body=body))


def fetch_error(text):
    return f'<OFP><fetch><userid>1</userid><static_id/><status>{text}</status><time>0.06</time></fetch></OFP>'


def test_unknown_user_id_is_refused():
    error = error_400(fetch_error('Error: Unknown UserID'))
    assert isinstance(error, OfpRefused)
    assert error.message == 'Error: is your pilotID correct?'
    assert 'Unknown UserID' in str(error)


def test_no_flight_plan_is_temporary_and_says_what_to_do():
    error = error_400(fetch_error('Error: No flight plan on file for the specified user'))
    assert type(error) is OfpError
    assert error.message == 'No OFP on SimBrief yet: create one'


@pytest.mark.parametrize('body', [
    fetch_error('Error: something SimBrief invents next year'),
    '', '<html><body>Bad Request</body></html>', 'not xml at all', '<OFP/>', '<OFP><fetch/></OFP>',
])
def test_any_other_400_is_temporary_never_a_lockout(body):
    error = error_400(body)
    assert type(error) is OfpError
    assert error.message == 'SimBrief refused the request'


def test_the_status_text_is_matched_ignoring_case():
    assert isinstance(error_400(fetch_error('ERROR: UNKNOWN USERID')), OfpRefused)


def test_a_refused_id_is_an_ofp_error_too():
    assert issubclass(OfpRefused, OfpError)


def test_long_garbage_bodies_are_cut_in_the_log_detail():
    assert len(str(error_400('x' * 5000))) < 300


# ---- airports, ISA, flight info ---------------------------------------------------------------------------

@pytest.mark.parametrize('name', NAMES)
def test_airports(name, ofp_root):
    assert SimBrief._airports(ofp_root(name)) == (expected.ORIGIN, expected.DESTINATION)


def test_airports_are_stripped_and_uppercased():
    root = ET.fromstring('<OFP><origin><icao_code> enal </icao_code></origin><destination><icao_code>engm</icao_code></destination></OFP>')
    assert SimBrief._airports(root) == ('ENAL', 'ENGM')


@pytest.mark.parametrize('xml', ['<OFP/>', '<OFP><origin><icao_code>ENAL</icao_code></origin></OFP>',
                                 '<OFP><origin><icao_code/></origin><destination><icao_code>ENGM</icao_code></destination></OFP>'])
def test_airports_missing(xml):
    with pytest.raises(OfpError):
        SimBrief._airports(ET.fromstring(xml))


@pytest.mark.parametrize('name', NAMES)
def test_dest_isa_is_the_deviation_at_the_last_fix(name, ofp_root):
    root = ofp_root(name)
    data = SimBrief._parse_ofp(root, expected.DESTINATION)
    last = root.findall('navlog/fix')[-1]
    assert last.findtext('ident') == 'ENGM'
    assert data.dest_isa == int(last.findtext('oat_isa_dev'))
    assert data.dest_metar == root.findtext('destination/metar')
    assert data.winds == expected.WINDS[name]


def test_dest_isa_falls_back_to_the_average_when_the_last_fix_is_not_the_destination(ofp_root):
    root = ofp_root('lido')
    assert SimBrief._parse_ofp(root, 'ZZZZ').dest_isa == int(root.findtext('general/avg_temp_dev')) == -7


@pytest.mark.parametrize('xml', [
    '<OFP><general><avg_temp_dev>3</avg_temp_dev></general></OFP>',  # no navlog
    '<OFP><navlog><fix><ident>ENGM</ident><oat_isa_dev>x</oat_isa_dev></fix></navlog></OFP>',  # not a number
    '<OFP><navlog><fix><ident>ENGM</ident></fix></navlog></OFP>',  # no deviation
    '<OFP><navlog><fix><ident>ABC</ident></fix></navlog></OFP>',  # no deviation at all
])
def test_unreadable_isa_is_a_managed_error(xml):
    with pytest.raises(OfpError):
        SimBrief._parse_ofp(ET.fromstring(xml), 'ENGM')


@pytest.mark.parametrize('name', NAMES)
def test_flight_info(name, ofp_root, plans, avitab):
    root = ofp_root(name)
    info = SimBrief(1, plans, avitab)._flight_info(root, 'ENAL', 'ENGM', 'ENALENGM')
    weights = root.find('weights')
    assert (info.origin, info.destination, info.callsign, info.co_route) == ('ENAL', 'ENGM', expected.CALLSIGN, 'ENALENGM')
    assert info.pax == weights.findtext('pax_count_actual')
    for field, tag in (('oew', 'oew'), ('cargo', 'cargo'), ('payload', 'payload'),
                       ('zfw', 'est_zfw'), ('tow', 'est_tow'), ('ldw', 'est_ldw')):
        value = weights.findtext(tag)
        assert getattr(info, field) == f"{value} kgs ({weight_transform(value, 'kgs')})"


def test_flight_info_without_weights_is_a_managed_error(plans, avitab):
    with pytest.raises(OfpError):
        SimBrief(1, plans, avitab)._flight_info(ET.fromstring('<OFP/>'), 'ENAL', 'ENGM', 'x')


def test_flight_info_display_lines():
    info = FlightInfo('ENAL', 'ENGM', 'NOZ413', 'ENALENGM', '1 kgs', '137', '2 kgs', '3 kgs', '4 kgs', '5 kgs', '6 kgs')
    assert info.display_lines() == [
        'CALLSIGN: NOZ413', 'CO ROUTE: ENALENGM', 'OEW: 1 kgs', 'PAX: 137', 'CARGO: 2 kgs',
        'PAYLOAD: 3 kgs', 'ZFW: 4 kgs', 'TOW: 5 kgs', 'LDW: 6 kgs',
    ]


def test_results_are_immutable_and_small():
    result = OfpResult(message='x')
    assert (result.request_id, result.flight, result.error, result.refused) == (None, None, None, False)
    with pytest.raises(AttributeError):
        result.message = 'y'
