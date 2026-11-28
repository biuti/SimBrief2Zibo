"""SimBrief: OFP download, fms file (CO ROUTE), UPLINK xml (b738x.xml), AviTab pdf.

Everything that runs on a worker thread and talks to SimBrief lives here:
network access, descent winds, SID / STAR extraction, uplink xml, weights.
"""

import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse
from xml.etree import ElementTree as ET

import requests

from . import log

DAYS = 2  # a fp file modified within this many days is considered recent
UPLINK_FILENAME = 'b738x'
PDF_FILENAME = 'ofp.pdf'
PDF_FOLDER = 'OFP'  # inside the AviTab folder


# ---- network --------------------------------------------------------------------

TIMEOUT = (5.0, 20.0)  # (connect, read) seconds


class FetchError(Exception):
    """Network problem or non-200 answer. ``status`` and ``body`` are set for HTTP errors."""

    def __init__(self, reason: str, status: int | None = None, body: str = '') -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status
        self.body = body


def unsecure_url(url: str) -> str:
    parts = urlparse(url)
    return urlunparse(parts._replace(scheme=parts.scheme.replace('https', 'http')))


def fetch(url: str, *, timeout: tuple[float, float] = TIMEOUT) -> requests.Response:
    """GET url, return the response or raise FetchError.

    On SSL errors (broken certificate stores on some systems) retry once over plain http.
    """
    try:
        try:
            response = requests.get(url, timeout=timeout)
        except requests.exceptions.SSLError as e:
            log.error(f"connection to {url} had to run in unsecure mode: {e}")
            response = requests.get(unsecure_url(url), timeout=timeout, verify=False)
    except requests.RequestException as e:
        raise FetchError(str(e)) from e

    if response.status_code != 200:
        raise FetchError(f"{response.status_code} - {response.reason}", status=response.status_code, body=response.text)
    return response


# ---- units ----------------------------------------------------------------------

KG_TO_LB = 2.20462262185
LB_TO_KG = 1 / KG_TO_LB


def weight_transform(weight: str | int, unit: str) -> str:
    """'60000', 'kgs' -> '132277 lbs'; any other unit is treated as lbs"""
    value = int(str(weight).strip() or 0)
    if unit == 'kgs':
        return f"{round(value * KG_TO_LB)} lbs"
    return f"{round(value * LB_TO_KG)} kgs"


# ---- descent winds --------------------------------------------------------------

type Wind = tuple[str, ...]  # (FL / altitude, direction/speed, temperature)

_LIDO_LIKE = ('RYR', 'LIDO', 'THY', 'ACA')


def no_winds() -> list[Wind]:
    return [('', '', '')] * 5


def _lido(source: str) -> list[Wind]:
    r"""
    LIDO: \n400 288/021 -54  400 320/020 -54  400 332/028 -55  350 330/022 -44\n380 272/019 ...
    """
    text = source.split('DESCENT')[1].split('\n\n')[0]
    return [tuple(line.split()[-3:]) for line in text.split('\n')[1:]]


def _ual_2018(source: str) -> list[Wind]:
    text = source.split('DESCENT WINDS')[1].split('STARTFWZPAD')[0]
    winds: list[Wind] = []
    for chunk in text.split('</tr><tr>')[1:5]:
        row = ET.XML(f"<html>{chunk}</html>")
        winds.append(tuple((cell.text or '').strip().replace('FL', '') or '+15' for cell in row))
    return winds


def _dal(source: str) -> list[Wind]:
    text = source.split('DESCENT FORECAST WINDS')[1].split('*')[0]
    columns = list(zip(*[line.split() for line in text.split('\n')[1:-1]]))
    last = [col[0] for col in columns].index('10000') + 1
    return [(col[0][:-2], f"{col[1][:2]}0/{col[1][-3:]}", '+15') for col in columns][:last]


def _swa(source: str) -> list[Wind]:
    r"""
    DESCENT WINDS\n   34000       30000  ...  05000\n 25/033M61   25/022M51  ...   <h2 ...>
    The table is followed by more html on the same line: no blank line to cut at.
    """
    header, _, rest = source.split('DESCENT WINDS')[1].strip().partition('\n')
    values = rest.split('\n')[0].split('<')[0]
    columns = list(zip(header.split(), values.split()))
    return [
        (alt[:-2], f"{wind[:2]}0{wind[2:6]}", f"{'+' if 'P' in wind else '-'}{wind[-2:]}")
        for alt, wind in columns
    ]


def _klm(source: str) -> list[Wind]:
    text = source.split('CRZ ALT')[1].split('DEFRTE')[0]
    lines = text.replace('FL', '').split('\n')[:3]
    return [(*line.split()[-2:], '+15') for line in lines]


# AAL, QFA have no descent winds in OFP
# AFR, DLH, UAE, JZA, JBU, GWI, EZY, ETD, EIN, BER, BAW, AWE have no 738 or are not operative
_BY_LAYOUT: dict[str, Callable[[str], list[Wind]]] = {
    'UAL 2018': _ual_2018,
    'DAL': _dal,
    'SWA': _swa,
    'KLM': _klm,
}


def extract_descent_winds(source: str | None, layout: str) -> list[Wind]:
    """Never raises: an unknown layout or a parsing failure gives empty winds,
    so the rest of the OFP (route, fuel, weights) is still usable."""
    if any(tag in layout for tag in _LIDO_LIKE):
        parser = _lido
    else:
        parser = _BY_LAYOUT.get(layout)
    if parser is None:
        return no_winds()
    try:
        return parser(source or '')
    except (ValueError, IndexError, AttributeError, ET.ParseError) as e:
        log.error(f"descent winds parsing failed for layout '{layout}': {e!r}")
        return no_winds()


# ---- SID / STAR -----------------------------------------------------------------

def extract_dep_arr(
    dep_icao: str, arr_icao: str, route: str, dep_rwy: str | None, arr_rwy: str | None
) -> tuple[list[str], list[str]]:
    """Return the (departure, arrival) lines to insert in the fms file."""
    rte = route.split()
    dep: list[str] = []
    arr: list[str] = []
    if not rte:
        return dep, arr

    log.debug(f"rte: {rte}")
    # Departure
    if dep_rwy:
        dep.append(f"DEPRWY RW{dep_rwy}")
    if rte[0].startswith(dep_icao):
        rte.pop(0)
    if len(rte) > 1:
        if '.' in rte[0]:  # SID.TRANS
            sid, trans = rte[0].split('.', 1)
            dep += [f"SID {sid}", f"SIDTRANS {trans}"]
        elif sum(c.isdigit() for c in rte[0]) == 1:  # SID
            dep.append(f"SID {rte[0]}")
            if not any(c.isdigit() for c in rte[1]):
                dep.append(f"SIDTRANS {rte[1]}")

    # Arrival
    if arr_rwy:
        arr.append(f"DESRWY RW{arr_rwy}")
    des = rte.pop() if rte and rte[-1].startswith(arr_icao) else None
    if len(rte) > 3 and rte[0] != rte[-1]:
        if '.' in rte[-1]:  # STAR.TRANS
            star, trans = rte[-1].split('.', 1)
            arr += [f"STAR {star}", f"STARTRANS {trans}"]
        elif sum(c.isdigit() for c in rte[-1]) == 1 or (arr_rwy and rte[-1].endswith(arr_rwy)):  # STAR
            arr.append(f"STAR {rte[-1]}")
            if not any(c.isdigit() for c in rte[-2]):
                arr.append(f"STARTRANS {rte[-2]}")
    if des and '/' in des:
        arr.append(f"APP {des.split('/', 1)[1]}")

    log.debug(f"dep: {dep} | arr: {arr}")
    return dep, arr


def insert_dep_arr(file: Path, dep: list[str], arr: list[str]) -> None:
    """Insert Navigraph-style details right after the ADEP / ADES lines of an fms file"""
    lines = file.read_text(encoding='utf-8').splitlines(keepends=True)
    # ADES first: inserting after ADEP would move it
    for header, extra in (('ADES', arr), ('ADEP', dep)):
        if not extra:
            continue
        idx = next((i for i, line in enumerate(lines) if line.startswith(header)), None)
        if idx is None:
            log.error(f"{header} line not found in {file.name}, procedures not inserted")
            continue
        if not lines[idx].endswith('\n'):
            lines[idx] += '\n'
        lines[idx + 1:idx + 1] = [f"{line}\n" for line in extra]
    file.write_text(''.join(lines), encoding='utf-8')


# ---- uplink xml -----------------------------------------------------------------

_SUMMARY = (
    '<div style="line-height:14px;font-size:13px"><pre><!--BKMK///OFP///0-->'
    '<!--BKMK///Summary and Fuel///1--><b>[ OFP ]\n'
    '--------------------------------------------------------------------</b>\nOFP 1\n\n'
)
_WIND = (
    '<h2 style="page-break-after: always;"> </h2><!--BKMK///Wind Information///1-->'
    '--------------------------------------------------------------------\n WIND INFORMATION \nDESCENT\n'
)
_WX = (
    '<h2 style="page-break-after: always;"> </h2><!--BKMK///Airport WX List///0-->'
    '<b>[ Airport WX List ]\n'
    '--------------------------------------------------------------------</b>\nDestination:\n'
)


def build_plan_html(dest_isa: int, winds: list[Wind], dest_metar: str, destination: str) -> str:
    isa = f"AVG ISA       {'M' if dest_isa < 0 else 'P'}{abs(dest_isa):03d}\n\n"
    wind_lines = '\n'.join(' '.join(row) for row in winds) + '\n\n'
    # drop the ICAO, split date/time from the group "281150Z" -> "281150 "
    metar = dest_metar.split()[1:]
    if metar:
        metar[0] = metar[0].replace('Z', ' ')
    return _SUMMARY + isa + _WIND + wind_lines + _WX + f"{destination}\nSA  {' '.join(metar)}\n"


def write_xml(ofp: ET.Element, folder: Path, filename: str = UPLINK_FILENAME) -> Path:
    """Atomic write: Zibo never sees a half written file. Raises OSError."""
    target = folder / f"{filename}.xml"
    tmp = target.with_name(target.name + '.tmp')
    ET.ElementTree(ofp).write(tmp, encoding='utf-8', xml_declaration=True)
    os.replace(tmp, target)
    return target


# ---- results --------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FlightInfo:
    origin: str
    destination: str
    callsign: str
    co_route: str
    oew: str
    pax: str
    cargo: str
    payload: str
    zfw: str
    tow: str
    ldw: str

    def display_lines(self) -> list[str]:
        """Lines shown in the OFP info widget"""
        rows = (
            ('CALLSIGN', self.callsign), ('CO ROUTE', self.co_route), ('OEW', self.oew),
            ('PAX', self.pax), ('CARGO', self.cargo), ('PAYLOAD', self.payload),
            ('ZFW', self.zfw), ('TOW', self.tow), ('LDW', self.ldw),
        )
        return [f"{label}: {value}" for label, value in rows]


@dataclass(frozen=True, slots=True)
class OfpResult:
    message: str  # shown in the widget info line
    request_id: str | None = None
    flight: FlightInfo | None = None  # None: no new OFP processed
    error: str | None = None  # technical detail, for the log
    refused: bool = False  # error is a refused pilot ID: do not retry until it is changed


# ---- OFP ------------------------------------------------------------------------

# parts of the OFP the aircraft does not need
_DROP_TAGS = frozenset({
    'fetch', 'aircraft', 'times', 'impacts', 'crew', 'notams', 'weather', 'sigmets', 'tracks',
    'database_updates', 'files', 'images', 'links', 'prefile',
    'vatsim_prefile', 'ivao_prefile', 'pilotedge_prefile', 'poscon_prefile', 'map_data',
})
_DROP_AIRPORT_TAGS = frozenset({'taf', 'notam'})


class OfpError(Exception):
    """Temporary failure (connection, parsing ...): the loop keeps trying.
    The message is meant for the widget, str(error) goes to the log."""

    def __init__(self, message: str, detail: object = None) -> None:
        super().__init__(message if detail is None else f"{message}: {detail}")
        self.message = message


class OfpRefused(OfpError):
    """SimBrief does not accept the pilot ID: no point in asking again until the user changes it"""


@dataclass(frozen=True, slots=True)
class OfpData:
    dest_isa: int
    dest_metar: str
    winds: list[Wind]


def shrink_xml(root: ET.Element) -> ET.Element:
    for child in list(root):
        if child.tag in _DROP_TAGS:
            root.remove(child)
    for tag in ('origin', 'destination', 'alternate'):
        for airport in root.findall(tag):
            for child in list(airport):
                if child.tag in _DROP_AIRPORT_TAGS:
                    airport.remove(child)
    return root


class SimBrief:
    """One query to SimBrief. Meant to run on a worker thread via ``SimBrief.run``."""

    def __init__(self, pilot_id: int | str, plans: Path, avitab: Path, request_id: str | None = None) -> None:
        self.pilot_id = pilot_id
        self.plans = plans  # X-Plane 'FMS plans' folder
        self.avitab = avitab  # AviTab plugin folder, may not exist
        self.request_id = request_id

    @property
    def xml_url(self) -> str:
        return f"https://www.simbrief.com/api/xml.fetcher.php?userid={self.pilot_id}"

    @classmethod
    def run(cls, pilot_id: int | str, plans: Path, avitab: Path, request_id: str | None = None) -> OfpResult:
        """Managed failures come back as OfpResult.error; anything else propagates."""
        try:
            return cls(pilot_id, plans, avitab, request_id).process()
        except OfpError as e:
            return OfpResult(message=e.message, request_id=request_id, error=str(e), refused=isinstance(e, OfpRefused))

    # ---- pipeline -------------------------------------------------------------------

    def process(self) -> OfpResult:
        root = self._fetch_ofp()
        request_id = root.findtext('params/request_id')
        if request_id is None:
            raise OfpError("Error parsing OFP data", "no request_id")
        if request_id == self.request_id:
            return OfpResult(message="No new OFP available", request_id=request_id)

        ofp = shrink_xml(root)
        origin, destination = self._airports(ofp)
        co_route = self._find_or_retrieve_fp(ofp, origin, destination)
        data = self._parse_ofp(ofp, destination)
        self._write_uplink(ofp, data, destination)
        flight = self._flight_info(ofp, origin, destination, co_route)
        if self.avitab.is_dir():
            self._retrieve_pdf(ofp)
        return OfpResult(message="All set!", request_id=request_id, flight=flight)

    def _fetch_ofp(self) -> ET.Element:
        try:
            text = fetch(self.xml_url).text
        except FetchError as e:
            if e.status == 400:
                raise self._answer_400(e) from e
            raise OfpError("Error trying to connect to SimBrief", e.reason) from e
        try:
            return ET.fromstring(text)
        except ET.ParseError as e:
            raise OfpError("Error parsing XML", e) from e

    @staticmethod
    def _answer_400(error: FetchError) -> OfpError:
        """SimBrief answers 400 + a small xml for every refusal, only its text tells them apart:
        'Error: Unknown UserID' (wrong ID) or 'Error: No flight plan on file for the specified user'
        (nothing to fetch yet: the normal state before the user creates the OFP).
        Anything else is treated as temporary: never lock the user out on a text we do not know."""
        try:
            status = ET.fromstring(error.body).findtext('fetch/status') or ''
        except ET.ParseError:
            status = error.body.strip()[:100]
        detail = f"{error.reason} - {status}" if status else error.reason
        text = status.lower()
        if 'unknown userid' in text:
            return OfpRefused("Error: is your pilotID correct?", detail)
        if 'no flight plan' in text:
            return OfpError("No OFP on SimBrief yet: create one", detail)
        return OfpError("SimBrief refused the request", detail)

    @staticmethod
    def _airports(ofp: ET.Element) -> tuple[str, str]:
        origin = ofp.findtext('origin/icao_code')
        destination = ofp.findtext('destination/icao_code')
        if not (origin and destination):
            raise OfpError("Error parsing OFP data", "missing origin / destination")
        return origin.strip().upper(), destination.strip().upper()

    def _find_or_retrieve_fp(self, ofp: ET.Element, origin: str, destination: str) -> str:
        """Name (stem) of the flight plan to use for CO ROUTE.

        From ver. 5.6+ the fms file is not needed for UPLINK anymore, but the user could have
        a fms file from Navigraph (with SID and STAR) or a fmx file from FMC: not usable for
        UPLINK, fine for CO ROUTE.
        """
        self.plans.mkdir(parents=True, exist_ok=True)
        cutoff = (datetime.now() - timedelta(days=DAYS)).timestamp()
        recent = []
        for f in self.plans.iterdir():
            if f.suffix in ('.fms', '.fmx') and f.stem.startswith(origin) and destination in f.stem:
                modified = f.stat().st_mtime
                if modified > cutoff:
                    recent.append((modified, f))
        if recent:
            return max(recent, key=lambda item: item[0])[1].stem

        # need to download the fms file from SimBrief
        directory = ofp.findtext('fms_downloads/directory')
        link = ofp.findtext('fms_downloads/xpe/link')
        if not (directory and link):
            raise OfpError("Error parsing OFP data", "no fms download link")
        file = self.plans / f"{origin}{destination}.fms"
        self._download(directory + link, file, "Error downloading fms file from SimBrief")

        route = ofp.findtext('api_params/route') or ''
        dep, arr = extract_dep_arr(
            origin, destination, route,
            dep_rwy=ofp.findtext('origin/plan_rwy'),
            arr_rwy=ofp.findtext('destination/plan_rwy'),
        )
        if dep or arr:
            insert_dep_arr(file, dep, arr)
        return file.stem

    @staticmethod
    def _parse_ofp(ofp: ET.Element, destination: str) -> OfpData:
        try:
            last_fix = ofp.findall('navlog/fix')[-1]
            if last_fix.findtext('ident') == destination:
                dest_isa = int(last_fix.findtext('oat_isa_dev'))
            else:
                dest_isa = int(ofp.findtext('general/avg_temp_dev'))  # use avg isa dev
        except (IndexError, TypeError, ValueError) as e:
            raise OfpError("Error parsing OFP data", f"ISA deviation: {e!r}") from e
        return OfpData(
            dest_isa=dest_isa,
            dest_metar=ofp.findtext('destination/metar') or '',
            winds=extract_descent_winds(ofp.findtext('text/plan_html'), ofp.findtext('params/ofp_layout') or ''),
        )

    @staticmethod
    def _flight_info_weights(weights: ET.Element, unit: str) -> dict[str, str]:
        def fmt(tag: str) -> str:
            value = weights.findtext(tag, '')
            return f"{value} {unit} ({weight_transform(value, unit)})"
        return {'oew': fmt('oew'), 'cargo': fmt('cargo'), 'payload': fmt('payload'),
                'zfw': fmt('est_zfw'), 'tow': fmt('est_tow'), 'ldw': fmt('est_ldw')}

    def _flight_info(self, ofp: ET.Element, origin: str, destination: str, co_route: str) -> FlightInfo:
        weights = ofp.find('weights')
        if weights is None:
            raise OfpError("Error parsing OFP data", "no weights")
        return FlightInfo(
            origin=origin,
            destination=destination,
            callsign=ofp.findtext('atc/callsign') or '',
            co_route=co_route,
            pax=weights.findtext('pax_count_actual') or '',
            **self._flight_info_weights(weights, ofp.findtext('params/units') or ''),
        )

    def _write_uplink(self, ofp: ET.Element, data: OfpData, destination: str) -> None:
        plan_html = ofp.find('text/plan_html')
        if plan_html is None:
            raise OfpError("Error parsing OFP data", "no plan_html")
        plan_html.text = build_plan_html(data.dest_isa, data.winds, data.dest_metar, destination)
        try:
            write_xml(ofp, self.plans)
        except OSError as e:
            raise OfpError("Error writing b738x.xml", e) from e

    def _retrieve_pdf(self, ofp: ET.Element) -> None:
        """AviTab copy of the OFP. Optional: a failure here must not discard the OFP."""
        directory = ofp.findtext('fms_downloads/directory')
        filename = ofp.findtext('fms_downloads/pdf/link')
        if not (directory and filename):
            log.error("no pdf link in OFP")
            return
        url = urljoin(directory, filename)
        folder = self.avitab / PDF_FOLDER
        log.debug(f"downloading SimBrief PDF from {url} to {folder / PDF_FILENAME}")
        try:
            folder.mkdir(exist_ok=True)
            self._download(url, folder / PDF_FILENAME, "Error downloading OFP pdf from SimBrief")
        except (OfpError, OSError) as e:
            log.error(f"AviTab pdf not updated: {e}")

    @staticmethod
    def _download(url: str, destination: Path, message: str) -> None:
        try:
            destination.write_bytes(fetch(url).content)
        except FetchError as e:
            raise OfpError(message, e.reason) from e
        except OSError as e:
            raise OfpError("Error writing FP file", e) from e
