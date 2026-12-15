"""
Integration tests for the Phase 6 Calendar connector service.

Boots the FastAPI app against the mock transport: connect → digest → accounts →
disconnect, plus the permission-engine gate refusing reads when the tool is
unregistered.
"""

from __future__ import annotations

import json
import os
import tempfile

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import integrations.calendar.api as cal_api
from integrations.mock_providers.calendar_mock import MockCalendarTransport
from packages.shared.permission_engine import (
    PermissionEngine,
    RiskTier,
    register_phase6_connector_tools,
)

_ORIGINAL_GET_CONNECTOR = cal_api.get_connector


def _make_client(transport: MockCalendarTransport) -> TestClient:
    cal_api._vault = None
    cal_api._connector = None
    os.environ["VIORUS_DATA_DIR"] = tempfile.mkdtemp(prefix="vioris-cal-test-")

    PermissionEngine.reset()
    register_phase6_connector_tools()

    def _patched_get_connector():
        from integrations.calendar.connector import CalendarConnector

        return CalendarConnector(cal_api.get_vault(), transport=transport)

    cal_api.get_connector = _patched_get_connector  # type: ignore[assignment]
    client = TestClient(cal_api.app)
    client.__enter__()
    return client


def test_digest_requires_no_account_first() -> None:
    transport = MockCalendarTransport()
    client = _make_client(transport)
    try:
        resp = client.get("/digest")
        assert resp.status_code == 409
        assert "connect/start" in resp.json()["detail"]
    finally:
        client.__exit__(None, None, None)


def test_full_connect_digest_disconnect_lifecycle() -> None:
    transport = MockCalendarTransport()
    transport._auth_scope = "https://www.googleapis.com/auth/calendar.readonly"
    client = _make_client(transport)
    try:
        start = client.post("/connect/start", json={"redirect_uri": "http://127.0.0.1:8447/authorized"})
        assert start.status_code == 200
        state = start.json()["state"]

        done = client.post("/connect/complete", params={"state": state, "code": "calcode"})
        assert done.status_code == 200
        assert done.json()["account"] == "mock-user@gmail.com"

        digest = client.get("/digest")
        assert digest.status_code == 200
        body = digest.json()
        assert body["account"] == "mock-user@gmail.com"
        assert body["total"] == 3
        titles = {e["title"] for e in body["events"]}
        assert "URGENT: project deadline review" in titles
        urgent = next(e for e in body["events"] if e["title"] == "URGENT: project deadline review")
        assert urgent["urgency"] == "high"

        accounts = client.get("/accounts").json()
        assert accounts[0]["account"] == "mock-user@gmail.com"
        assert "read" in accounts[0]["permission_explanation"].lower()

        rev = client.post("/disconnect/mock-user@gmail.com")
        assert rev.status_code == 200
        assert transport.revoked is True
        assert client.get("/accounts").json() == []
    finally:
        client.__exit__(None, None, None)


def test_digest_blocked_when_tool_unregistered() -> None:
    transport = MockCalendarTransport()
    client = _make_client(transport)
    try:
        client.post("/connect/start", json={})
        state = client.post("/connect/start", json={}).json()["state"]
        client.post("/connect/complete", params={"state": state, "code": "c"})
        assert client.get("/digest").status_code == 200

        PermissionEngine._registry.pop("calendar.read_upcoming", None)
        resp = client.get("/digest")
        assert resp.status_code == 403
        from packages.shared.schemas import ToolRegistration

        PermissionEngine.register(
            ToolRegistration(
                tool_name="calendar.read_upcoming",
                tier=RiskTier.OBSERVE,
                confirmation_required=False,
                description="restored",
            )
        )
    finally:
        client.__exit__(None, None, None)


def test_health_reports_registration() -> None:
    transport = MockCalendarTransport()
    client = _make_client(transport)
    try:
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["calendar_read_upcoming_observed"] is True
    finally:
        client.__exit__(None, None, None)


# ── real-account wiring: OAuth callback + credential resolution ──────────────


def test_oauth_callback_completes_connection_and_hides_secrets() -> None:
    transport = MockCalendarTransport()
    transport._auth_scope = "https://www.googleapis.com/auth/calendar.readonly"
    client = _make_client(transport)
    try:
        start = client.post("/connect/start", json={})
        assert start.status_code == 200
        assert start.json()["scopes"] == "read"
        state = start.json()["state"]

        callback = client.get(f"/oauth/authorized?state={state}&code=mockcode")
        assert callback.status_code == 200
        assert "Calendar connected" in callback.text
        assert "mock-user@gmail.com" in callback.text
        assert "read-only" in callback.text.lower()
        assert "mockcode" not in callback.text
        assert "client_secret" not in callback.text.lower()

        assert client.get("/accounts").json()[0]["account"] == "mock-user@gmail.com"
        assert client.get("/digest").status_code == 200
    finally:
        client.__exit__(None, None, None)


def test_oauth_callback_reports_provider_error_honestly() -> None:
    client = _make_client(MockCalendarTransport())
    try:
        callback = client.get("/oauth/authorized?error=access_denied")
        assert callback.status_code == 200
        assert "not connected" in callback.text
        assert "access_denied" in callback.text
        assert client.get("/accounts").json() == []
    finally:
        client.__exit__(None, None, None)


def test_oauth_callback_rejects_missing_or_unknown_state() -> None:
    client = _make_client(MockCalendarTransport())
    try:
        assert client.get("/oauth/authorized").status_code == 400
        assert client.get("/oauth/authorized?code=only-code").status_code == 400
        assert client.get("/oauth/authorized?state=only-state").status_code == 400
        unknown = client.get("/oauth/authorized?state=unknown&code=c")
        assert unknown.status_code == 400
        assert "not connected" in unknown.text
        assert client.get("/accounts").json() == []
    finally:
        client.__exit__(None, None, None)


def _clear_calendar_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "VIORIS_CALENDAR_CLIENT_ID",
        "VIORIS_CALENDAR_CLIENT_SECRET",
        "VIORUS_CALENDAR_CLIENT_ID",
        "VIORUS_CALENDAR_CLIENT_SECRET",
    ):
        monkeypatch.delenv(name, raising=False)


def test_credentials_prefer_vioris_env_names(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_calendar_env(monkeypatch)
    monkeypatch.setenv("VIORIS_CALENDAR_CLIENT_ID", "canonical-id")
    monkeypatch.setenv("VIORIS_CALENDAR_CLIENT_SECRET", "canonical-secret")
    monkeypatch.setenv("VIORUS_CALENDAR_CLIENT_ID", "legacy-id")
    monkeypatch.setenv("VIORUS_CALENDAR_CLIENT_SECRET", "legacy-secret")
    assert cal_api._credentials() == ("canonical-id", "canonical-secret")


def test_credentials_fall_back_to_gitignored_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    _clear_calendar_env(monkeypatch)
    monkeypatch.setenv("VIORIS_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("VIORUS_DATA_DIR", raising=False)
    (tmp_path / "calendar_credentials.json").write_text(
        json.dumps({"client_id": "file-id", "client_secret": "file-secret"}),
        encoding="utf-8",
    )
    assert cal_api._credentials() == ("file-id", "file-secret")


def test_corrupt_credentials_file_fails_closed(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    _clear_calendar_env(monkeypatch)
    monkeypatch.setenv("VIORIS_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("VIORUS_DATA_DIR", raising=False)
    (tmp_path / "calendar_credentials.json").write_text("{not json", encoding="utf-8")
    assert cal_api._credentials() == ("", "")


def test_missing_credentials_stop_connector_with_503(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    _clear_calendar_env(monkeypatch)
    monkeypatch.setenv("VIORIS_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("VIORUS_DATA_DIR", raising=False)
    monkeypatch.setattr(cal_api, "get_connector", _ORIGINAL_GET_CONNECTOR)
    monkeypatch.setattr(cal_api, "_connector", None)
    with pytest.raises(HTTPException) as exc:
        cal_api.get_connector()
    assert exc.value.status_code == 503
    assert "not configured" in exc.value.detail
    with TestClient(cal_api.app) as client:
        assert client.post("/connect/start", json={}).status_code == 503