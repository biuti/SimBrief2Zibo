"""simbrief.fetch / FetchError / unsecure_url"""

import pytest
import requests

from fakes.http import response
from PI_SimBrief2Zibo.scripts import simbrief
from PI_SimBrief2Zibo.scripts.simbrief import FetchError, fetch, unsecure_url

URL = 'https://www.simbrief.com/api/xml.fetcher.php?userid=1'


def test_fetch_returns_the_response(monkeypatch):
    seen = {}

    def fake_get(url, **kwargs):
        seen.update(url=url, **kwargs)
        return response('<OFP/>')

    monkeypatch.setattr(requests, 'get', fake_get)
    assert fetch(URL).text == '<OFP/>'
    assert seen == {'url': URL, 'timeout': simbrief.TIMEOUT}  # always a timeout: a hung server can't block the thread


@pytest.mark.parametrize('status', [400, 404, 500, 503])
def test_http_errors_carry_status_reason_and_body(monkeypatch, status):
    monkeypatch.setattr(requests, 'get', lambda url, **kw: response('the body', status))
    with pytest.raises(FetchError) as error:
        fetch(URL)
    assert error.value.status == status
    assert error.value.body == 'the body'
    assert str(status) in error.value.reason and error.value.reason == str(error.value)


@pytest.mark.parametrize('exc', [
    requests.exceptions.ConnectionError('no network'),
    requests.exceptions.ConnectTimeout('slow'),
    requests.exceptions.ReadTimeout('slower'),
    requests.exceptions.TooManyRedirects('loop'),
])
def test_network_problems_become_fetch_errors_without_status(monkeypatch, exc):
    def fake_get(url, **kwargs):
        raise exc
    monkeypatch.setattr(requests, 'get', fake_get)
    with pytest.raises(FetchError) as error:
        fetch(URL)
    assert error.value.status is None and error.value.body == ''
    assert error.value.__cause__ is exc


def test_ssl_error_retries_once_over_plain_http_and_says_so(monkeypatch, xp):
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        if len(calls) == 1:
            raise requests.exceptions.SSLError('certificate verify failed')
        return response('ok')

    monkeypatch.setattr(requests, 'get', fake_get)
    assert fetch(URL).text == 'ok'
    assert calls[0][0] == URL and 'verify' not in calls[0][1]
    assert calls[1][0] == 'http://www.simbrief.com/api/xml.fetcher.php?userid=1' and calls[1][1]['verify'] is False
    assert any('unsecure mode' in m for m in xp.logged)


def test_ssl_fallback_that_fails_too(monkeypatch):
    def fake_get(url, **kwargs):
        raise requests.exceptions.SSLError('still broken')
    monkeypatch.setattr(requests, 'get', fake_get)
    with pytest.raises(FetchError):
        fetch(URL)


def test_ssl_fallback_http_error_is_reported(monkeypatch):
    answers = iter([requests.exceptions.SSLError('x'), response('', 404)])

    def fake_get(url, **kwargs):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(requests, 'get', fake_get)
    with pytest.raises(FetchError) as error:
        fetch(URL)
    assert error.value.status == 404


@pytest.mark.parametrize('url, expected', [
    ('https://atis.guru/atis/ESSA', 'http://atis.guru/atis/ESSA'),
    ('https://www.simbrief.com/a?x=1&y=2', 'http://www.simbrief.com/a?x=1&y=2'),
    ('http://already.plain/x', 'http://already.plain/x'),
])
def test_unsecure_url(url, expected):
    assert unsecure_url(url) == expected
