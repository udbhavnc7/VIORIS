"""Gateway integration for the real WhatsApp Web connector."""

import pytest
from fastapi.testclient import TestClient

from services.api_gateway.app import main as gw
from services.api_gateway.app.pairing import PairingStore


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VIORIS_DATA_DIR", str(tmp_path))
    gw._store = PairingStore(secret="test-secret")
    with TestClient(gw.app) as c:
        pair = c.post("/auth/device/pair", json={"name": "whatsapp-phone"}).json()
        exchange = c.post(
            "/auth/device/exchange",
            json={"device_id": pair["device_id"], "token": pair["pairing_token"]},
        ).json()
        c.auth_headers = {"Authorization": f"Bearer {exchange['jwt']}"}
        yield c


def _fake_whatsapp(captured, response):
    async def fake(method, path, *, params=None, body=None):
        captured.update({"method": method, "path": path, "params": params, "body": body})
        return response

    return fake


def test_link_flow_proxies_start_and_complete(client, monkeypatch):
    captured = []

    async def fake(method, path, *, params=None, body=None):
        captured.append((method, path, body, params))
        return (
            {"session_ref": "whatsapp-web", "linked": True}
            if path == "/link/start"
            else {"account": "whatsapp-web", "scopes": ["read"]}
        )

    monkeypatch.setattr(gw, "_whatsapp_request", fake)
    start = client.post(
        "/v1/whatsapp/link/start", headers=client.auth_headers, json={"session_name": "phone"}
    )
    complete = client.post(
        "/v1/whatsapp/link/complete",
        headers=client.auth_headers,
        json={"session_ref": "whatsapp-web"},
    )
    assert start.status_code == 200
    assert start.json()["linked"] is True
    assert complete.json()["result"]["account"] == "whatsapp-web"
    assert captured == [
        ("POST", "/link/start", {"session_name": "phone"}, None),
        ("POST", "/link/complete", None, {"session_ref": "whatsapp-web"}),
    ]


def test_digest_is_observe_only_and_forwards_params(client, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        gw,
        "_whatsapp_request",
        _fake_whatsapp(captured, {"account": "whatsapp-web", "entries": []}),
    )
    r = client.get(
        "/v1/whatsapp/digest?hours=48&max_messages=5&session_ref=whatsapp-web",
        headers=client.auth_headers,
    )
    assert r.status_code == 200
    assert r.json()["digest"]["entries"] == []
    assert captured["method"] == "GET"
    assert captured["params"] == {
        "hours": 48,
        "max_messages": 5,
        "session_ref": "whatsapp-web",
    }


def test_send_forwards_approval_keys_without_bypassing_ledger(client, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        gw,
        "_whatsapp_request",
        _fake_whatsapp(captured, {"message_id": "wa_sent_1", "replay": False}),
    )
    r = client.post(
        "/v1/whatsapp/send",
        headers=client.auth_headers,
        json={
            "recipient": "Disha",
            "content": "On my way",
            "idempotency_key": "step-7",
            "task_id": "task-1",
            "step_id": "step-7",
        },
    )
    assert r.status_code == 200
    assert r.json()["result"]["message_id"] == "wa_sent_1"
    assert captured["body"]["idempotency_key"] == "step-7"
    assert captured["body"]["task_id"] == "task-1"
    assert captured["body"]["step_id"] == "step-7"


def test_send_requires_an_idempotency_key(client):
    r = client.post(
        "/v1/whatsapp/send",
        headers=client.auth_headers,
        json={"recipient": "Disha", "content": "On my way"},
    )
    assert r.status_code == 422


def test_whatsapp_routes_require_a_paired_device(client):
    assert client.post("/v1/whatsapp/link/start", json={}).status_code == 401
    assert client.get("/v1/whatsapp/sessions").status_code == 401
    assert client.get("/v1/whatsapp/digest").status_code == 401
    assert client.post("/v1/whatsapp/send", json={}).status_code == 401
