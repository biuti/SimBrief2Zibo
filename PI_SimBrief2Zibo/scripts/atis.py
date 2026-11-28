"""D-ATIS from a public web service (HTML scraping)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from html import unescape

from . import log
from .simbrief import FetchError, fetch


class DatisService(StrEnum):
    GURU = 'atis.guru'
    RUDICLOUD = 'atis.rudicloud.com'
    REPORT = 'atis.report'


@dataclass(frozen=True, slots=True)
class AtisResult:
    icao: str
    section: str  # 'origin' | 'destination'
    text: str | None = None  # None: D-ATIS not available
    error: str | None = None
    stamp: str | None = None  # when the service collected it: 'YYYY-MM-DD HH:MM UTC'


def atis_url(service: DatisService, icao: str) -> str:
    match service:
        case DatisService.GURU:
            return f"https://atis.guru/atis/{icao}"
        case DatisService.RUDICLOUD:
            return f"https://atis.rudicloud.com/a/{icao}"
        case DatisService.REPORT:
            return f"https://atis.report/a/{icao}"


_GURU_TITLES = {'origin': 'Departure ATIS', 'destination': 'Arrival ATIS'}
_GURU_BLOCK = '<div class="atis">'


def _clean(text: str) -> str:
    """HTML entities to characters, no tabs, no trailing blanks"""
    return '\n'.join(line.strip() for line in unescape(text).replace('\t', '').replace('\r', '').splitlines()).strip()


def parse_atis(service: DatisService, html: str, section: str) -> str | None:
    """The D-ATIS text for 'origin' | 'destination', None if the page has none."""
    if service is DatisService.GURU:
        # METAR and TAF cards use the same markup as the ATIS ones: find the block by the card title
        title = html.find(_GURU_TITLES[section])
        block = html.find(_GURU_BLOCK, title) if title >= 0 else -1
        if block < 0 or 'card-title' in html[title + len(_GURU_TITLES[section]):block]:
            return None  # no such card, or the next block belongs to another card
        # the text ends at the first tag: closing div, or markup injected by the browser
        return _clean(html[block + len(_GURU_BLOCK):].split('<')[0]) or None

    marker = '<div class="atis-text">'
    if marker not in html:
        return None
    return html.split(marker)[1].split('</div>')[0].replace('\n\t', '\n').strip()


def parse_stamp(service: DatisService, html: str, section: str) -> str | None:
    """When atis.guru collected the D-ATIS (the page keeps the last one asked by a user, it can be old)"""
    if service is not DatisService.GURU:
        return None
    title = html.find(_GURU_TITLES[section])
    block = html.find(_GURU_BLOCK, title) if title >= 0 else -1
    if block < 0:
        return None
    subtitle = html.rfind('card-subtitle', title, block)
    if subtitle < 0:
        return None
    return html[html.find('>', subtitle) + 1:html.find('<', subtitle)].strip() or None


def describe_age(stamp: str, now: datetime | None = None) -> str:
    """'2026-11-28 09:09 UTC' -> '40 min ago' / '3 h ago' / '12 days ago'; '' if stamp is not understood"""
    try:
        then = datetime.strptime(stamp, '%Y-%m-%d %H:%M UTC').replace(tzinfo=UTC)
    except ValueError:
        return ''
    minutes = max(0, int(((now or datetime.now(UTC)) - then).total_seconds() // 60))
    if minutes < 90:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // 1440} days ago"


def fetch_atis(service: DatisService, icao: str, section: str) -> AtisResult:
    """Worker thread entry point"""
    try:
        html = fetch(atis_url(service, icao)).text
    except FetchError as e:
        log.debug("D-ATIS %s: %s", icao, e.reason)
        return AtisResult(icao, section, error=e.reason)
    text = parse_atis(service, html, section)
    stamp = parse_stamp(service, html, section) if text else None
    return AtisResult(icao, section, text=text, stamp=stamp)
