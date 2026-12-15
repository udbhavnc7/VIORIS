"""Resolve OAuth client credentials for local connectors.

Canonical environment variables are ``VIORIS_<SERVICE>_CLIENT_ID`` and
``VIORIS_<SERVICE>_CLIENT_SECRET``; the historical ``VIORUS_`` spelling is
still accepted as a fallback. As a chat-safe alternative, the same values can
live in a gitignored ``<service>_credentials.json`` inside the local data
directory.

Environment variables win. A corrupt or unreadable credentials file fails
closed with empty values instead of raising. Values are never logged or
returned by an API; callers only use them to build an OAuth transport.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .data_dir import data_dir


def resolve_oauth_credentials(
    service: str, directory: Path | None = None
) -> tuple[str, str]:
    """Return ``(client_id, client_secret)`` for ``service`` or two empties."""
    prefix = service.upper()
    client_id = os.getenv(f"VIORIS_{prefix}_CLIENT_ID") or os.getenv(
        f"VIORUS_{prefix}_CLIENT_ID", ""
    )
    client_secret = os.getenv(f"VIORIS_{prefix}_CLIENT_SECRET") or os.getenv(
        f"VIORUS_{prefix}_CLIENT_SECRET", ""
    )
    if client_id and client_secret:
        return client_id, client_secret

    base = directory if directory is not None else data_dir()
    cred_file = base / f"{service}_credentials.json"
    if cred_file.exists():
        try:
            data = json.loads(cred_file.read_text("utf-8"))
            if isinstance(data, dict):
                client_id = client_id or str(data.get("client_id") or "")
                client_secret = client_secret or str(data.get("client_secret") or "")
        except (OSError, ValueError):
            # Corrupt or unreadable file fails closed: empty credentials.
            pass
    return client_id, client_secret
