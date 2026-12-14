"""The local data directory is resolved consistently across services.

The canonical override is ``VIORIS_DATA_DIR``; the misspelled
``VIORUS_DATA_DIR`` is kept as a backwards-compatible fallback because older
connector modules and local scripts used it.
"""

from __future__ import annotations

from pathlib import Path

from packages.shared.data_dir import data_dir, data_path


class TestDataDir:
    def test_default_is_vioris_data(self, monkeypatch):
        monkeypatch.delenv("VIORIS_DATA_DIR", raising=False)
        monkeypatch.delenv("VIORUS_DATA_DIR", raising=False)
        assert data_dir() == Path("vioris_data")

    def test_canonical_env_wins(self, monkeypatch, tmp_path):
        monkeypatch.setenv("VIORIS_DATA_DIR", str(tmp_path))
        monkeypatch.setenv("VIORUS_DATA_DIR", "legacy-should-lose")
        assert data_dir() == tmp_path

    def test_legacy_spelling_still_works(self, monkeypatch, tmp_path):
        monkeypatch.delenv("VIORIS_DATA_DIR", raising=False)
        monkeypatch.setenv("VIORUS_DATA_DIR", str(tmp_path))
        assert data_dir() == tmp_path

    def test_data_path_joins_parts(self, monkeypatch, tmp_path):
        monkeypatch.setenv("VIORIS_DATA_DIR", str(tmp_path))
        monkeypatch.delenv("VIORUS_DATA_DIR", raising=False)
        assert data_path("task_runner.db") == tmp_path / "task_runner.db"

    def test_connector_vault_honours_canonical_dir(self, monkeypatch, tmp_path):
        """A connector that used to read the misspelled variable must follow
        the canonical override too (token vault + key land in that directory)."""
        monkeypatch.setenv("VIORIS_DATA_DIR", str(tmp_path))
        monkeypatch.delenv("VIORUS_DATA_DIR", raising=False)

        from integrations.bookmarks import api as bookmarks_api

        monkeypatch.setattr(bookmarks_api, "_vault", None)
        bookmarks_api.get_vault()
        assert (tmp_path / "tokens.db").exists()
        assert (tmp_path / "token.key").exists()
        monkeypatch.setattr(bookmarks_api, "_vault", None)
