"""atis.guru pages: parsing, timestamps, age. Pages are in tests/data/atis, saved with curl."""

from datetime import UTC, datetime

import pytest

from PI_SimBrief2Zibo.scripts.atis import AtisResult, DatisService, atis_url, describe_stamp, parse_atis, parse_stamp

GURU = DatisService.GURU


@pytest.fixture
def pages(atis_html):
    return {name: atis_html(name) for name in ('dep-arr-eu', 'dep-arr-us', 'arr-eu', 'no_atis')}


def arrival(html):
    return parse_atis(GURU, html, 'destination')


def departure(html):
    return parse_atis(GURU, html, 'origin')


# ---- text -------------------------------------------------------------------------------------------------

def test_eu_airport_with_both_atis(pages):
    page = pages['dep-arr-eu']  # ESSA
    assert arrival(page).splitlines()[:4] == ['ESSA ARR ATIS W', '0850Z ILS.', 'RWY 26', 'RWY 26 RWYCC 5 5 5.']
    assert arrival(page).endswith('TMS04 DPMS04 QNH 1040HPA')
    assert departure(page).splitlines()[:3] == ['ESSA DEP ATIS O', '0550Z RWY 19R', 'RWY 19R RWYCC 5 5 5.']
    assert departure(page).endswith('TMS08 DPMS09 QNH 1039HPA')


def test_us_airport_with_both_atis(pages):
    page = pages['dep-arr-us']  # KJFK
    assert arrival(page).startswith('KJFK ARR ATIS A\n0851Z -  KJFK ATIS INFO A 0851Z. 27014G22KT\n10SM FEW110')
    assert arrival(page).endswith('...ADVS YOU HAVE INFO A.')
    # this departure ATIS is a single long line
    assert departure(page).count('\n') == 1 and departure(page).endswith('...ADVS YOU HAVE INFO W.')


def test_airport_with_the_arrival_atis_only(pages):
    page = pages['arr-eu']  # LFBP
    assert arrival(page).startswith('LFBP ARR ATIS E\n0735Z\nEXPECT ILS RWY 31')
    assert arrival(page).endswith('RPT RECEIPT OF ATIS E')
    assert departure(page) is None  # the old index based parser returned the METAR here


def test_airport_without_any_atis(pages):
    assert arrival(pages['no_atis']) is None and departure(pages['no_atis']) is None


@pytest.mark.parametrize('name', ['dep-arr-eu', 'dep-arr-us', 'arr-eu', 'no_atis'])
@pytest.mark.parametrize('section', ['origin', 'destination'])
def test_results_are_clean_text(name, section, pages):
    text = parse_atis(GURU, pages[name], section)
    if text is not None:
        assert text == text.strip()
        assert not any(bad in text for bad in ('<', '>', '&#', '\t', '\r'))
        assert not text.startswith(('METAR', 'TAF'))  # METAR and TAF cards look like ATIS cards
        assert all(line == line.strip() for line in text.splitlines())


def test_the_page_has_a_placeholder_before_the_real_content(pages):
    """Blazor sends 'No ATIS available...' first and the data after </html>: the parser must not be fooled"""
    page = pages['dep-arr-eu']
    assert 'No ATIS available' in page and page.index('No ATIS available') < page.index('Arrival ATIS')
    assert arrival(page) is not None


def test_entities_of_a_raw_page_become_characters():
    page = '<h5 class="card-title">Arrival ATIS</h5><div class="atis">ESSA ARR&#xA;&#x9;RWY 26&#xD;&#xA;QNH 1040 &amp; more</div>'
    assert arrival(page) == 'ESSA ARR\nRWY 26\nQNH 1040 & more'


def test_markup_injected_inside_the_text_ends_it():
    """A browser 'save as' adds ads inside the div: the text stops at the first tag"""
    page = '<h5 class="card-title">Arrival ATIS</h5><div class="atis">LINE ONE\n\tLINE TWO <div class="ad">AD</div></div>'
    assert arrival(page) == 'LINE ONE\nLINE TWO'


def test_a_title_without_its_own_text_is_not_matched_with_another_card():
    page = ('<h5 class="card-title">Departure ATIS</h5><div class="col-sm"></div>'
            '<h5 class="card-title">METAR</h5><div class="atis">METAR ENGM 1</div>')
    assert departure(page) is None


def test_empty_text_is_not_available():
    assert arrival('<h5 class="card-title">Arrival ATIS</h5><div class="atis">  </div>') is None


# ---- timestamps -------------------------------------------------------------------------------------------

@pytest.mark.parametrize('name, section, stamp', [
    ('dep-arr-eu', 'destination', '2026-11-28 09:09 UTC'),
    ('dep-arr-eu', 'origin', '2026-11-28 05:59 UTC'),
    ('dep-arr-us', 'destination', '2026-11-28 09:24 UTC'),
    ('dep-arr-us', 'origin', '2026-11-28 05:10 UTC'),
    ('arr-eu', 'destination', '2026-10-20 08:02 UTC'),  # this page is a month old when it was saved
    ('arr-eu', 'origin', None),
    ('no_atis', 'origin', None),
    ('no_atis', 'destination', None),
])
def test_stamp(name, section, stamp, pages):
    assert parse_stamp(GURU, pages[name], section) == stamp


def test_a_card_without_a_subtitle_has_no_stamp():
    page = '<h5 class="card-title">Arrival ATIS</h5><div class="atis">TEXT</div>'
    assert arrival(page) == 'TEXT' and parse_stamp(GURU, page, 'destination') is None


@pytest.mark.parametrize('service', [DatisService.RUDICLOUD, DatisService.REPORT])
def test_other_services_have_no_stamp(service, pages):
    assert parse_stamp(service, pages['dep-arr-eu'], 'origin') is None


NOW = datetime(2026, 11, 28, 9, 24, tzinfo=UTC)


@pytest.mark.parametrize('stamp, now, expected', [
    ('2026-11-28 09:09 UTC', NOW, '0909Z (15 min old)'),
    ('2026-11-28 09:24 UTC', NOW, '0924Z (0 min old)'),
    ('2026-11-28 07:55 UTC', NOW, '0755Z (89 min old)'),
    ('2026-11-28 07:54 UTC', NOW, '0754Z (1 h old)'),  # from 90 minutes: hours
    ('2026-11-28 05:59 UTC', NOW, '0559Z (3 h old)'),
    ('2026-11-28 03:24 UTC', NOW, '0324Z (6 h old)'),  # exactly 6 hours is not a warning yet
    ('2026-11-28 03:23 UTC', NOW, '0323Z (*** MORE THAN 6 HOURS OLD ***)'),
    ('2026-10-20 08:02 UTC', NOW, '20 Oct 0802Z (*** MORE THAN 6 HOURS OLD ***)'),  # not today: the date is shown
    ('2026-11-27 23:50 UTC', datetime(2026, 11, 28, 1, 0, tzinfo=UTC), '27 Nov 2350Z (70 min old)'),
    ('2026-11-28 09:30 UTC', NOW, '0930Z (0 min old)'),  # a clock a bit ahead is not "negative age"
])
def test_describe_stamp(stamp, now, expected):
    assert describe_stamp(stamp, now) == expected


@pytest.mark.parametrize('stamp', ['', 'yesterday', '2026-11-28 09:09', '28/11/2026 09:09 UTC'])
def test_describe_stamp_with_an_unreadable_stamp_is_empty(stamp):
    assert describe_stamp(stamp, NOW) == ''


def test_describe_stamp_defaults_to_now():
    fresh = datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')
    assert 'min old)' in describe_stamp(fresh)
    assert 'MORE THAN 6 HOURS OLD' in describe_stamp('2000-01-01 00:00 UTC')


# ---- services -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize('service, url', [
    (DatisService.GURU, 'https://atis.guru/atis/ESSA'),
    (DatisService.RUDICLOUD, 'https://atis.rudicloud.com/a/ESSA'),
    (DatisService.REPORT, 'https://atis.report/a/ESSA'),
])
def test_urls(service, url):
    assert atis_url(service, 'ESSA') == url


@pytest.mark.parametrize('service', [DatisService.RUDICLOUD, DatisService.REPORT])
def test_offline_services_keep_their_old_parsing(service):
    """atis.rudicloud.com and atis.report are offline: only the old logic is kept, on a made up page"""
    page = '<div class="atis-text">LINE ONE\n\tLINE TWO</div>'
    assert parse_atis(service, page, 'origin') == 'LINE ONE\nLINE TWO'
    assert parse_atis(service, '<html></html>', 'origin') is None


def test_the_enum_values_are_the_site_names():
    assert [s.value for s in DatisService] == ['atis.guru', 'atis.rudicloud.com', 'atis.report']
    assert DatisService.GURU == 'atis.guru'


def test_result_defaults():
    result = AtisResult('ENGM', 'destination')
    assert (result.text, result.error, result.stamp) == (None, None, None)
