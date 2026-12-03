"""SimBrief.run from the OFP download to the files Zibo reads, on the mocked network"""

import os
import shutil
import time
import xml.etree.ElementTree as ET

import pytest

import expected
from PI_SimBrief2Zibo.scripts import simbrief
from PI_SimBrief2Zibo.scripts.simbrief import SimBrief, weight_transform

NAMES = list(expected.LAYOUTS)
PILOT = 462802


def run(plans, avitab, request_id=None):
    return SimBrief.run(PILOT, plans, avitab, request_id)


def plan_html(plans):
    return ET.parse(plans / 'b738x.xml').getroot().findtext('text/plan_html')


# ---- every saved OFP --------------------------------------------------------------------------------------------

@pytest.mark.parametrize('name', NAMES)
def test_the_whole_run_for_every_saved_ofp(name, web, ofp_text, plans, avitab):
    web.ofp = ofp_text(name)
    root = ET.fromstring(web.ofp)

    result = run(plans, avitab)

    assert (result.error, result.message, result.refused) == (None, 'All set!', False)
    assert result.request_id == root.findtext('params/request_id')
    flight = result.flight
    assert (flight.origin, flight.destination, flight.callsign) == (expected.ORIGIN, expected.DESTINATION, expected.CALLSIGN)
    assert flight.co_route == 'ENALENGM' and flight.zfw == f"{root.findtext('weights/est_zfw')} kgs ({weight_transform(root.findtext('weights/est_zfw'), 'kgs')})"

    # the uplink: winds, ISA and metar in the format Zibo reads
    html = plan_html(plans)
    winds = html.split('DESCENT\n')[1].split('\n\n')[0]
    assert winds == '\n'.join(' '.join(w) for w in expected.WINDS[name])
    isa = int(root.findall('navlog/fix')[-1].findtext('oat_isa_dev'))
    assert f"AVG ISA       {'M' if isa < 0 else 'P'}{abs(isa):03d}\n" in html
    metar = root.findtext('destination/metar').split()[1:]
    assert f"Destination:\nENGM\nSA  {metar[0].replace('Z', ' ')} {' '.join(metar[1:])}\n" in html
    assert len(html) < 3000  # the original plan is gone: only what the aircraft uses is left

    # the files, and nothing else
    assert sorted(p.name for p in plans.iterdir()) == ['ENALENGM.fms', 'b738x.xml']
    assert web.count('xml.fetcher.php') == 1 and web.count('.fms') == 1 and web.count('.pdf') == 0
    assert web.calls[0] == f'https://www.simbrief.com/api/xml.fetcher.php?userid={PILOT}'


@pytest.mark.parametrize('name', NAMES)
def test_sid_and_star_are_in_the_fms_file(name, web, ofp_text, plans, avitab):
    web.ofp = ofp_text(name)
    run(plans, avitab)
    lines = (plans / 'ENALENGM.fms').read_text(encoding='utf-8').splitlines()
    arrival = expected.ARRIVAL_LIDO if name == 'lido' else expected.ARRIVAL
    assert lines[lines.index('ADEP ENAL') + 1:][:len(expected.DEPARTURE)] == expected.DEPARTURE
    assert lines[lines.index('ADES ENGM') + 1:][:len(arrival)] == arrival
    assert 'SIDTRANS' not in ''.join(lines) and 'STARTRANS' not in ''.join(lines)  # SimBrief reports none


def test_the_procedures_come_from_the_ofp_not_from_the_route(web, plans, avitab):
    """LIMC -> LIEA, reported by a user: the route starts with the name of the SID transition (ROB6Q)"""
    root = ET.fromstring(web.ofp)
    for path, value in {
        'origin/icao_code': 'LIMC', 'destination/icao_code': 'LIEA', 'origin/plan_rwy': '35R', 'destination/plan_rwy': '02',
        'general/sid_ident': 'SRN6L', 'general/sid_trans': 'ROB6Q', 'general/star_ident': 'MINK1Y', 'general/star_trans': '',
        'api_params/route': 'ROB6Q ROBAS TINKU ROMPO L5 MINKA MINK1Y', 'fms_downloads/xpe/link': 'LIMCLIEA_XPE_1796199633.fms',
    }.items():
        root.find(path).text = value
    web.ofp = ET.tostring(root, encoding='unicode')

    result = run(plans, avitab)

    assert result.error is None and result.flight.co_route == 'LIMCLIEA'
    lines = (plans / 'LIMCLIEA.fms').read_text(encoding='utf-8').splitlines()
    assert lines[lines.index('ADEP LIMC') + 1:][:3] == ['DEPRWY RW35R', 'SID SRN6L', 'SIDTRANS ROB6Q']
    assert lines[lines.index('ADES LIEA') + 1] == 'DESRWY RW02' and lines[lines.index('ADES LIEA') + 2] == 'STAR MINK1Y'
    assert lines[lines.index('ADES LIEA') + 3] == 'NUMENR 3'  # no STARTRANS: SimBrief has none


def test_a_route_typed_with_dct_changes_nothing(web, plans, avitab):
    """Reported by a user: SimBrief keeps the DCT the pilot typed in api_params/route"""
    root = ET.fromstring(web.ofp)
    root.find('api_params/route').text = 'GIGI1F GIGIR DCT KEMIV DCT BELGU BELG3L'
    web.ofp = ET.tostring(root, encoding='unicode')
    run(plans, avitab)
    lines = (plans / 'ENALENGM.fms').read_text(encoding='utf-8').splitlines()
    assert lines[lines.index('ADEP ENAL') + 1:][:2] == expected.DEPARTURE
    assert lines[lines.index('ADES ENGM') + 1:][:2] == expected.ARRIVAL_LIDO


def test_the_uplink_is_valid_xml_with_what_the_aircraft_reads(web, plans, avitab):
    run(plans, avitab)
    uplink = ET.parse(plans / 'b738x.xml').getroot()
    for path in ('params/request_id', 'origin/icao_code', 'destination/icao_code', 'navlog/fix/ident', 'weights/pax_count_actual',
                 'atc/callsign', 'text/plan_html'):
        assert uplink.findtext(path) is not None, path
    assert uplink.find('weather') is None and uplink.find('notams') is None


def test_weights_in_the_widget_lines_are_both_units(web, ofp_text, plans, avitab):
    web.ofp = ofp_text('aca')
    lines = run(plans, avitab).flight.display_lines()
    assert lines[0] == 'CALLSIGN: NOZ413' and lines[3] == 'PAX: 174'
    assert lines[2] == f"OEW: 42890 kgs ({weight_transform('42890', 'kgs')})"
    assert lines[6].startswith('ZFW: 59072 kgs (130231 lbs)')


# ---- the same OFP again, a new OFP -------------------------------------------------------------------------------

def test_the_same_ofp_changes_nothing(web, plans, avitab):
    first = run(plans, avitab)
    before = (plans / 'b738x.xml').read_bytes()
    calls = len(web.calls)

    again = run(plans, avitab, first.request_id)

    assert (again.message, again.flight, again.error, again.request_id) == ('No new OFP available', None, None, first.request_id)
    assert len(web.calls) == calls + 1 and web.calls[-1].endswith(f'userid={PILOT}')  # one query, no downloads
    assert (plans / 'b738x.xml').read_bytes() == before


def test_a_new_ofp_replaces_the_uplink(web, ofp_text, plans, avitab):
    web.ofp = ofp_text('lido')
    first = run(plans, avitab)
    web.ofp = ofp_text('ryr')

    second = run(plans, avitab, first.request_id)

    assert second.flight and second.request_id != first.request_id
    assert plan_html(plans).split('DESCENT\n')[1].split('\n\n')[0].startswith('350 232/038 -62')


def test_the_fms_of_the_same_route_is_reused_for_a_while(web, ofp_text, plans, avitab):
    """The fms downloaded for the first OFP is still recent: the second OFP of the route does not download it again"""
    first = run(plans, avitab)
    web.ofp = ofp_text('ryr')
    second = run(plans, avitab, first.request_id)
    assert second.flight.co_route == 'ENALENGM' and web.count('.fms') == 1


# ---- which fms is CO ROUTE ------------------------------------------------------------------------------------------

def age(path, days):
    t = time.time() - days * 86400
    os.utime(path, (t, t))


@pytest.mark.parametrize('suffix', ['.fms', '.fmx'])
def test_a_recent_flight_plan_of_the_route_is_used_and_left_alone(suffix, web, plans, avitab):
    mine = plans / f'ENALENGM_nav{suffix}'
    mine.write_text('FROM NAVIGRAPH', encoding='utf-8')
    age(mine, 1 / 24)

    result = run(plans, avitab)

    assert result.flight.co_route == 'ENALENGM_nav'
    assert web.count('.fms') == 0 and mine.read_text(encoding='utf-8') == 'FROM NAVIGRAPH'


def test_an_old_flight_plan_is_ignored_and_the_fms_is_downloaded(web, plans, avitab):
    old = plans / 'ENALENGM_nav.fms'
    old.write_text('OLD', encoding='utf-8')
    age(old, 3)  # DAYS is 2

    result = run(plans, avitab)

    assert result.flight.co_route == 'ENALENGM'
    assert web.count('.fms') == 1 and old.read_text(encoding='utf-8') == 'OLD'


def test_modified_time_counts_not_creation_time(web, plans, avitab):
    """An old file edited a minute ago is a recent flight plan"""
    edited = plans / 'ENALENGM_nav.fms'
    edited.write_text('EDITED NOW', encoding='utf-8')
    age(edited, 10)
    edited.write_text('EDITED NOW', encoding='utf-8')
    assert run(plans, avitab).flight.co_route == 'ENALENGM_nav'


def test_the_most_recently_modified_flight_plan_wins(web, plans, avitab):
    for name, days in (('ENAL_a_ENGM.fms', 1.5), ('ENAL_b_ENGM.fms', 0.2), ('ENAL_c_ENGM.fmx', 1.0)):
        file = plans / name
        file.write_text('x', encoding='utf-8')
        age(file, days)
    assert run(plans, avitab).flight.co_route == 'ENAL_b_ENGM'


@pytest.mark.parametrize('name', ['EDDFLIRF.fms', 'ENALENGM.txt', 'XENALENGM.fms', 'ENAL.fms', 'ENGMENAL.fms'])
def test_other_files_are_not_flight_plans_of_the_route(name, web, plans, avitab):
    (plans / name).write_text('x', encoding='utf-8')
    assert run(plans, avitab).flight.co_route == 'ENALENGM'
    assert web.count('.fms') == 1


def test_a_missing_fms_plans_folder_is_created(web, plans, avitab):
    shutil.rmtree(plans)
    assert run(plans, avitab).error is None
    assert (plans / 'b738x.xml').exists()


# ---- AviTab pdf --------------------------------------------------------------------------------------------------------

def test_the_pdf_goes_to_avitab(web, plans, avitab_dir):
    result = run(plans, avitab_dir)
    assert result.error is None
    assert (avitab_dir / 'OFP' / 'ofp.pdf').read_bytes() == b'%PDF-1.4 fake'
    root = ET.fromstring(web.ofp)
    assert web.calls[-1] == root.findtext('fms_downloads/directory') + root.findtext('fms_downloads/pdf/link')


def test_without_avitab_the_pdf_is_not_even_requested(web, plans, avitab):
    run(plans, avitab)
    assert web.count('.pdf') == 0 and not avitab.exists()


def test_a_failing_pdf_download_does_not_discard_the_ofp(web, plans, avitab_dir, xp):
    web.pdf_status = 500
    result = run(plans, avitab_dir)
    assert result.error is None and result.flight and result.message == 'All set!'
    assert (plans / 'b738x.xml').exists() and not (avitab_dir / 'OFP' / 'ofp.pdf').exists()
    assert any('AviTab pdf not updated' in m for m in xp.logged)


def test_an_unwritable_pdf_folder_does_not_discard_the_ofp(web, plans, avitab_dir, xp):
    (avitab_dir / 'OFP').write_text('a file where the folder should be', encoding='utf-8')
    result = run(plans, avitab_dir)
    assert result.error is None and result.flight
    assert any('AviTab pdf not updated' in m for m in xp.logged)


def test_an_ofp_without_pdf_link_is_fine(web, plans, avitab_dir, xp):
    web.ofp = web.ofp.replace('<pdf>', '<nopdf>').replace('</pdf>', '</nopdf>')
    assert run(plans, avitab_dir).error is None
    assert any('no pdf link' in m for m in xp.logged)


# ---- what goes wrong ----------------------------------------------------------------------------------------------------

def fetch_error(text):
    return f'<OFP><fetch><userid>1</userid><static_id/><status>{text}</status><time>0.06</time></fetch></OFP>'


def test_connection_problem_is_a_temporary_error(web, plans, avitab):
    import requests
    web.error = requests.exceptions.ConnectionError('no network')
    result = run(plans, avitab, 'previous')
    assert (result.message, result.refused, result.flight) == ('Error trying to connect to SimBrief', False, None)
    assert 'no network' in result.error
    assert result.request_id == 'previous'  # the loop keeps what it had
    assert not (plans / 'b738x.xml').exists()


@pytest.mark.parametrize('status', [404, 500, 503])
def test_server_errors_are_temporary(status, web, plans, avitab):
    web.ofp_status = status
    result = run(plans, avitab)
    assert (result.message, result.refused) == ('Error trying to connect to SimBrief', False)
    assert str(status) in result.error


def test_400_unknown_user_id_is_refused(web, plans, avitab):
    web.ofp_status, web.ofp_body = 400, fetch_error('Error: Unknown UserID')
    result = run(plans, avitab)
    assert (result.refused, result.message) == (True, 'Error: is your pilotID correct?')


def test_400_no_flight_plan_waits_for_the_ofp(web, plans, avitab):
    web.ofp_status, web.ofp_body = 400, fetch_error('Error: No flight plan on file for the specified user')
    result = run(plans, avitab)
    assert (result.refused, result.message) == (False, 'No OFP on SimBrief yet: create one')
    assert result.error


@pytest.mark.parametrize('body', ['', 'Bad Request', fetch_error('Error: whatever')])
def test_400_anything_else_is_temporary(body, web, plans, avitab):
    web.ofp_status, web.ofp_body = 400, body
    result = run(plans, avitab)
    assert (result.refused, result.message) == (False, 'SimBrief refused the request')


def test_answer_that_is_not_xml(web, plans, avitab):
    web.ofp = '<OFP><broken'
    result = run(plans, avitab)
    assert result.message == 'Error parsing XML' and not result.refused


def test_ofp_without_request_id(web, plans, avitab):
    web.ofp = '<OFP><params/></OFP>'
    assert run(plans, avitab).message == 'Error parsing OFP data'


def remove(xml, path):
    root = ET.fromstring(xml)
    parent_path, _, tag = path.rpartition('/')
    parent = root.find(parent_path) if parent_path else root
    parent.remove(parent.find(tag))
    return ET.tostring(root, encoding='unicode')


@pytest.mark.parametrize('path', ['origin', 'destination', 'weights', 'text/plan_html', 'navlog'])
def test_ofp_missing_something_essential_is_a_managed_error(path, web, plans, avitab):
    web.ofp = remove(web.ofp, path)
    result = run(plans, avitab)
    assert result.message == 'Error parsing OFP data' and result.flight is None and result.error


def test_ofp_without_download_links(web, plans, avitab):
    web.ofp = remove(web.ofp, 'fms_downloads')
    assert run(plans, avitab).message == 'Error parsing OFP data'


def test_fms_download_failure(web, plans, avitab):
    web.fms_status = 404
    result = run(plans, avitab)
    assert result.message == 'Error downloading fms file from SimBrief' and '404' in result.error
    assert not (plans / 'b738x.xml').exists()


def test_fms_write_failure(web, plans, avitab, monkeypatch):
    from pathlib import Path

    def read_only(self, data):
        raise OSError('read-only file system')
    monkeypatch.setattr(Path, 'write_bytes', read_only)
    result = run(plans, avitab)
    assert result.message == 'Error writing FP file' and 'read-only' in result.error


def test_uplink_write_failure(web, plans, avitab, monkeypatch):
    def full_disk(*args, **kwargs):
        raise OSError('disk full')
    monkeypatch.setattr(simbrief, 'write_xml', full_disk)
    result = run(plans, avitab)
    assert result.message == 'Error writing b738x.xml' and 'disk full' in result.error


def test_a_bug_is_not_swallowed(web, plans, avitab, monkeypatch):
    """Only the failures the plugin knows come back as results: anything else reaches the caller (and the log)"""
    def bug(*args, **kwargs):
        raise RuntimeError('a bug')
    monkeypatch.setattr(simbrief, 'build_plan_html', bug)
    with pytest.raises(RuntimeError, match='a bug'):
        run(plans, avitab)
