"""Shared OAuth client-credential resolution (env wins, file fallback)."""

from __future__ import annotations

import json

from packages.shared.oauth_credentials import resolve_oauth_credentials


def _clear(monkeypatch, service: str = "calendar") -> None:
    prefix = service.upper()
    for name in (
        f"VIORIS_{prefix}_CLIENT_ID",
        f"VIORIS_{prefix}_CLIENT_SECRET",
        f"VIORUS_{prefix}_CLIENT_ID",
        f"VIORUS_{prefix}_CLIENT_SECRET",
    ):
        monkeypatch.delenv(name, raising=False)


def test_environment_wins_and_canonical_spelling_is_preferred(monkeypatch, tmp_path) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("VIORUS_CALENDAR_CLIENT_ID", "legacy-id")
    monkeypatch.setenv("VIORUS_CALENDAR_CLIENT_SECRET", "legacy-secret")
    monkeypatch.setenv("VIORIS_CALENDAR_CLIENT_ID", "canonical-id")
    monkeypatch.setenv("VIORIS_CALENDAR_CLIENT_SECRET", "canonical-secret")
    (tmp_path / "calendar_credentials.json").write_text(
        json.dumps({"client_id": "file-id", "client_secret": "file-secret"}), encoding="utf-8"
    )
    assert resolve_oauth_credentials("calendar", tmp_path) == ("canonical-id", "canonical-secret")


def test_legacy_environment_names_still_work(monkeypatch, tmp_path) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("VIORUS_GMAIL_CLIENT_ID", "legacy-id")
    monkeypatch.setenv("VIORUS_GMAIL_CLIENT_SECRET", "legacy-secret")
    assert resolve_oauth_credentials("gmail", tmp_path) == ("legacy-id", "legacy-secret")


def test_gitignored_file_is_the_fallback(monkeypatch, tmp_path) -> None:
    _clear(monkeypatch)
    (tmp_path / "calendar_credentials.json").write_text(
        json.dumps({"client_id": "file-id", "client_secret": "file-secret"}), encoding="utf-8"
    )
    assert resolve_oauth_credentials("calendar", tmp_path) == ("file-id", "file-secret")


def test_partial_environment_is_completed_from_file(monkeypatch, tmp_path) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("VIORIS_CALENDAR_CLIENT_ID", "env-id")
    (tmp_path / "calendar_credentials.json").write_text(
        json.dumps({"client_id": "file-id", "client_secret": "file-secret"}), encoding="utf-8"
    )
    assert resolve_oauth_credentials("calendar", tmp_path) == ("env-id", "file-secret")


def test_corrupt_or_non_object_file_fails_closed(monkeypatch, tmp_path) -> None:
    _clear(monkeypatch)
    (tmp_path / "calendar_credentials.json").write_text("{not json", encoding="utf-8")
    assert resolve_oauth_credentials("calendar", tmp_path) == ("", "")
    (tmp_path / "calendar_credentials.json").write_text('["not", "an", "object"]', encoding="utf-8")
    assert resolve_oauth_credentials("calendar", tmp_path) == ("", "")
    (tmp_path / "calendar_credentials.json").write_text(
        json.dumps({"client_id": None, "client_secret": None}), encoding="utf-8"
    )
    assert resolve_oauth_credentials("calendar", tmp_path) == ("", "")


def test_missing_file_returns_empty_values(monkeypatch, tmp_path) -> None:
    _clear(monkeypatch)
    assert resolve_oauth_credentials("calendar", tmp_path) == ("", "")
