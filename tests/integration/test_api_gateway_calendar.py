"""Gateway integration for the real, read-only Calendar connector."""

import pytest
from fastapi.testclient import TestClient

from services.api_gateway.app import main as gw
from services.api_gateway.app.pairing import PairingStore


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VIORIS_DATA_DIR", str(tmp_path))
    gw._store = PairingStore(secret="test-secret")
    with TestClient(gw.app) as c:
        pair = c.post("/auth/device/pair", json={"name": "calendar-phone"}).json()
        exchange = c.post(
            "/auth/device/exchange",
            json={"device_id": pair["device_id"], "token": pair["pairing_token"]},
        ).json()
        c.auth_headers = {"Authorization": f"Bearer {exchange['jwt']}"}
        yield c


def _fake_calendar(captured, response):
    async def fake(method, path, *, params=None, body=None):
        captured.update({"method": method, "path": path, "params": params, "body": body})
        return response

    return fake


def test_calendar_connect_start_is_read_only(client, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        gw,
        "_calendar_request",
        _fake_calendar(captured, {"state": "st_1", "authorize_url": "https://accounts.google.com/x"}),
    )
    r = client.post("/v1/calendar/connect/start", headers=client.auth_headers, json={})
    assert r.status_code == 200
    assert r.json()["state"] == "st_1"
    assert captured["method"] == "POST"
    assert captured["path"] == "/connect/start"
    # No write-scope knob exists on the read-only Calendar proxy.
    assert captured["body"] == {}


def test_calendar_connect_start_forwards_redirect_uri(client, monkeypatch):
    captured = {}
    monkeypatch.setattr(gw, "_calendar_request", _fake_calendar(captured, {"state": "st_2"}))
    r = client.post(
        "/v1/calendar/connect/start",
        headers=client.auth_headers,
        json={"redirect_uri": "http://127.0.0.1:8447/oauth/authorized"},
    )
    assert r.status_code == 200
    assert captured["body"] == {"redirect_uri": "http://127.0.0.1:8447/oauth/authorized"}


def test_calendar_connect_complete_proxies_state_and_code(client, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        gw, "_calendar_request", _fake_calendar(captured, {"account": "me@gmail.com"})
    )
    r = client.post(
        "/v1/calendar/connect/complete?state=st_1&code=abc",
        headers=client.auth_headers,
    )
    assert r.status_code == 200
    assert r.json()["result"] == {"account": "me@gmail.com"}
    assert captured["params"] == {"state": "st_1", "code": "abc"}


def test_calendar_digest_and_accounts_proxy_with_paired_device(client, monkeypatch):
    captured = []

    async def fake(method, path, *, params=None, body=None):
        captured.append((method, path, params))
        return {"events": []} if path == "/digest" else [{"account": "me@gmail.com"}]

    monkeypatch.setattr(gw, "_calendar_request", fake)
    digest = client.get(
        "/v1/calendar/digest?hours=48&max_results=5&account=me@gmail.com",
        headers=client.auth_headers,
    )
    assert digest.status_code == 200
    assert digest.json()["digest"] == {"events": []}
    accounts = client.get("/v1/calendar/accounts", headers=client.auth_headers)
    assert accounts.json()["accounts"] == [{"account": "me@gmail.com"}]
    assert captured == [
        ("GET", "/digest", {"hours": 48, "max_results": 5, "account": "me@gmail.com"}),
        ("GET", "/accounts", None),
    ]


def test_calendar_disconnect_proxies_account(client, monkeypatch):
    captured = {}
    monkeypatch.setattr(gw, "_calendar_request", _fake_calendar(captured, {"disconnected": True}))
    r = client.post("/v1/calendar/disconnect/me@gmail.com", headers=client.auth_headers)
    assert r.status_code == 200
    assert r.json()["result"] == {"disconnected": True}
    assert captured["path"] == "/disconnect/me@gmail.com"


def test_calendar_routes_require_a_paired_device(client):
    assert client.post("/v1/calendar/connect/start", json={}).status_code == 401
    assert client.post("/v1/calendar/connect/complete?state=s&code=c").status_code == 401
    assert client.get("/v1/calendar/accounts").status_code == 401
    assert client.get("/v1/calendar/digest").status_code == 401
    assert client.post("/v1/calendar/disconnect/x").status_code == 401


def test_calendar_exposes_no_write_routes(client):
    for path in ("/v1/calendar/events", "/v1/calendar/create", "/v1/calendar/react"):
        assert client.post(path, headers=client.auth_headers, json={}).status_code == 404


def test_connections_marks_calendar_live_only_when_connector_started(client, monkeypatch):
    monkeypatch.setenv("VIORIS_DEMO_CONNECTORS", "1")
    monkeypatch.setenv("VIORUS_CALENDAR_URL", "http://calendar.test")
    monkeypatch.delenv("VIORIS_CALENDAR_LIVE", raising=False)

    async def fake_probe(url: str, timeout: float = 1.2):
        if url.startswith("http://calendar.test"):
            return True, "reachable (HTTP 200)"
        return False, "not reachable"

    monkeypatch.setattr(gw, "_probe", fake_probe)

    def calendar_item() -> dict:
        r = client.get("/v1/connections", headers=client.auth_headers)
        assert r.status_code == 200
        return next(item for item in r.json()["connections"] if item["id"] == "calendar")

    demo = calendar_item()
    assert demo["configured"] is True
    assert demo["mode"] == "demo"

    monkeypatch.setenv("VIORIS_CALENDAR_LIVE", "1")
    live = calendar_item()
    assert live["configured"] is True
    assert live["mode"] == "live"
    assert live["note"] == ""
