"""fetch_atis on the mocked network, with the saved atis.guru pages"""

import pytest
import requests

from PI_SimBrief2Zibo.scripts.atis import DatisService, fetch_atis

GURU = DatisService.GURU


def test_both_atis_of_an_airport(web, atis_html):
    web.atis_html = atis_html('dep-arr-eu')
    arrival = fetch_atis(GURU, 'ESSA', 'destination')
    departure = fetch_atis(GURU, 'ESSA', 'origin')
    assert web.calls == ['https://atis.guru/atis/ESSA'] * 2
    assert (arrival.icao, arrival.section, arrival.error) == ('ESSA', 'destination', None)
    assert arrival.text.startswith('ESSA ARR ATIS W') and arrival.stamp == '2026-11-28 09:09 UTC'
    assert departure.text.startswith('ESSA DEP ATIS O') and departure.stamp == '2026-11-28 05:59 UTC'


def test_us_page(web, atis_html):
    web.atis_html = atis_html('dep-arr-us')
    result = fetch_atis(GURU, 'KJFK', 'origin')
    assert result.text.startswith('KJFK DEP ATIS W') and result.stamp == '2026-11-28 05:10 UTC'


def test_airport_with_one_atis(web, atis_html):
    web.atis_html = atis_html('arr-eu')
    assert fetch_atis(GURU, 'LFBP', 'destination').text.startswith('LFBP ARR ATIS E')
    missing = fetch_atis(GURU, 'LFBP', 'origin')
    assert (missing.text, missing.stamp, missing.error) == (None, None, None)


def test_airport_without_atis(web, atis_html):
    web.atis_html = atis_html('no_atis')
    result = fetch_atis(GURU, 'LFBB', 'destination')
    assert (result.text, result.stamp, result.error) == (None, None, None)


@pytest.mark.parametrize('status', [404, 500, 503])
def test_server_error(status, web):
    web.atis_status = status
    result = fetch_atis(GURU, 'ESSA', 'origin')
    assert result.text is None and str(status) in result.error


def test_connection_error(web):
    web.error = requests.exceptions.ConnectionError('offline')
    result = fetch_atis(GURU, 'ESSA', 'origin')
    assert result.text is None and 'offline' in result.error


@pytest.mark.parametrize('service, url', [
    (DatisService.RUDICLOUD, 'https://atis.rudicloud.com/a/ESSA'),
    (DatisService.REPORT, 'https://atis.report/a/ESSA'),
])
def test_offline_services_are_still_queried_the_old_way(service, url, web):
    """Both sites are offline (probably for good): the code is kept, checked here only on a made up page"""
    web.atis_html = '<div class="atis-text">ESSA ATIS\n\tRWY 26</div>'
    result = fetch_atis(service, 'ESSA', 'origin')
    assert web.calls == [url] and result.text == 'ESSA ATIS\nRWY 26' and result.stamp is None
