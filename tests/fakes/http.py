"""Real requests.Response objects for the mocked network"""

import requests

REASONS = {200: 'OK', 400: 'Bad Request', 404: 'Not Found', 500: 'Internal Server Error', 503: 'Service Unavailable'}


def response(content: str | bytes = '', status: int = 200) -> requests.Response:
    r = requests.Response()
    r._content = content if isinstance(content, bytes) else content.encode('utf-8')
    r.encoding = 'utf-8'
    r.status_code = status
    r.reason = REASONS.get(status, 'Unknown')
    return r
