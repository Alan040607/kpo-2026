import httpx
import pytest
from fastapi import HTTPException

from gateway import clients


@pytest.mark.parametrize("error,expected", [(httpx.ConnectError("offline"), 503), (httpx.ReadTimeout("slow"), 504)])
def test_network_errors(monkeypatch, error, expected):
    original = httpx.Client
    def handler(request):
        raise error
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    with pytest.raises(HTTPException) as caught:
        clients.request("Store", "GET", "http://store/health")
    assert caught.value.status_code == expected


def test_invalid_json(monkeypatch):
    monkeypatch.setattr(clients, "request", lambda *a, **k: httpx.Response(200, text="not json"))
    with pytest.raises(HTTPException) as caught:
        clients.json_request("Analyze", "GET", "http://analysis/reports/a")
    assert caught.value.status_code == 502
