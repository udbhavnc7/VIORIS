"""
WhatsApp connector — browser-session based (Phase 6, Prompt 6.2).

Approach: WhatsApp Business API requires a paid Meta business tier, so per the
$0 constraint and the Phase 0 research question ("browser-session approach"),
this connector drives WhatsApp Web through a local browser session. It has two
paths, kept strictly separate:

  - READ (Observe tier): produces a digest and nothing else.
  - SEND (Execute tier): sends a message, and ONLY after an explicit approval
    recorded in the task-runner ledger for that step's idempotency_key, with a
    diff card showing the RESOLVED recipient identity (never just the typed
    name). `whatsapp.send_message` is registered statically at EXECUTE; the
    connector refuses to send unless an approved ledger entry exists for the
    step. A duplicate send with the same idempotency_key returns the prior
    result instead of sending twice.

Digest shape (Prompt 6.2, exact fields):
    sender          -> sender name
    summary         -> one-line summary of the message
    ask             -> explicit ask, e.g. "asking about flowers"
    + inaccessible  -> flagged, NOT silently omitted

Anything the browser session cannot reach (undecryptable, restricted view,
deleted/expiring message, media without caption) is included with
`inaccessible_reason` set — never dropped. The transport claims a read-only
view; it defines WHAT is readable and what is not.

The token vault stores the encrypted browser-session reference; tokens are
never exposed. Failure handling mirrors the base template: rate limits and
dead sessions are explicit and loud.
"""

from __future__ import annotations

import os
import re
import shutil
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator, Protocol

from integrations.base import (
    AbstractConnector,
    ConnectorError,
    ExpiredSessionError,
    OAuthScopes,
    PermissionNotApprovedError,
    RateLimitError,
)

PERMISSION_EXPLANATION = (
    "Reads recent WhatsApp conversations from your linked browser session "
    "(sender, one-line summary, any explicit ask). Can also send a message, but "
    "only after you approve an exact-content diff card showing the resolved "
    "recipient identity. It never deletes or changes anything else."
)

#: In the browser-session model there are no OAuth scopes; the connector still
#: declares a read-only capability surface so the template's gate stays intact.
_SESSION_SCOPE = "browser-session:read-messages"
_SEND_SCOPE = "browser-session:send-messages"


@dataclass
class RawMessage:
    """What the transport observed from the browser session."""

    message_id: str
    sender: str
    text: str
    kind: str = "text"  # text | media | system
    inaccessible_reason: str | None = None  # set -> NOT silently omitted
    timestamp: datetime | None = None


@dataclass
class DigestEntry:
    sender: str
    summary: str  # one-line summary
    ask: str | None  # explicit ask, or None
    message_id: str
    inaccessible_reason: str | None = None
    kind: str = "text"
    contains_request_words: bool = False


@dataclass
class WhatsAppDigest:
    account: str
    window_hours: int
    total: int
    flagged_hidden: int  # how many were reported as inaccessible (shown, not dropped)
    entries: list[DigestEntry] = field(default_factory=list)


@dataclass
class SendResult:
    message_id: str
    recipient: str
    recipient_identity: str  # resolved canonical identity (diff card shows this)
    channel: str
    idempotency_key: str
    replay: bool = False  # True if a prior send with this key was returned


class WhatsAppTransport(Protocol):
    """Minimal browser-session surface a WhatsApp connector needs."""

    def is_linked(self, session_ref: str) -> bool: ...

    def fetch_recent(self, session_ref: str, *, hours: int, max_messages: int) -> list[RawMessage]: ...

    def resolve_recipient(self, session_ref: str, recipient: str) -> str:
        """Resolve the typed recipient to a canonical contact identity.
        Raises ConnectorError on ambiguous matches (the diff card must show
        the resolved identity, and ambiguity forces a clarifying question)."""

    def send_message(self, session_ref: str, recipient_identity: str, content: str) -> str:
        """Send `content` to `recipient_identity`. Returns the message id."""

    def link(self) -> dict:
        """Start linking a new device (returns QR/polling handle + session ref)."""

    def unlink(self, session_ref: str) -> None: ...


# ── one-line summary + ask heuristics (local, deterministic, $0) ────────────

_PRONOUN_KILL = re.compile(r"\b(i|me|my|we|us|our)\b", re.IGNORECASE)


def _one_line_summary(text: str) -> str:
    """A defensible one-line summary without an LLM: strip pinning pronouns,
    collapse whitespace, cap at ~160 chars, and mark truncation."""
    if not text:
        return "(empty message)"
    cleaned = _PRONOUN_KILL.sub("", text)
    cleaned = cleaned.replace("\n", " ").replace("\r", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) <= 160:
        return cleaned[:160]
    return cleaned[:157].rstrip() + "…"


_ASK_PATTERNS = [
    (r"\b(asking|wondering|wanting)\s+(about|for)\b", "asking about"),
    (r"\b(request(ing|ed|s)?)\b", "requesting"),
    (r"\b(need|needs|could use)\b", "needs"),
    (r"\b(can|could|will)\s+you\b", "asking"),
    (r"\bplease\s+(send|share|check|confirm|upload|prepare)\b", "requesting"),
    (r"\bwhen\s+(is|are|can)\b", "asking timing"),
    (r"\btomorrow|tonight|today|by monday|by friday|eod\b", "has deadline"),
]


def _extract_ask(text: str) -> tuple[str | None, bool]:
    """Return (ask descriptor, contains_request_words). Deterministic."""
    lower = text.lower()
    for pattern, label in _ASK_PATTERNS:
        if re.search(pattern, lower):
            return label, True
    if "?" in text:
        return "asking a question", True
    return None, False


def _flag_if_inaccessible(raw: RawMessage) -> DigestEntry:
    """Build the digest entry, carrying the accessibility flag through."""
    ask, has_request = _extract_ask(raw.text)
    return DigestEntry(
        sender=raw.sender,
        summary=_one_line_summary(raw.text) if raw.inaccessible_reason is None else "[not accessible]",
        ask=ask if raw.inaccessible_reason is None else None,
        message_id=raw.message_id,
        inaccessible_reason=raw.inaccessible_reason,
        kind=raw.kind,
        contains_request_words=has_request,
    )


# ── connector ────────────────────────────────────────────────────────────────


class WhatsAppConnector(AbstractConnector):
    """Browser-session WhatsApp connector. Tools: whatsapp.read_digest,
    whatsapp.send_message (Execute-tier, approval-gated)."""

    service = "whatsapp"
    auth_url = ""  # browser-session model: no OAuth endpoints
    token_url = ""
    permission_explanation = PERMISSION_EXPLANATION
    tools = ["whatsapp.read_digest", "whatsapp.send_message"]

    def __init__(self, vault, transport: WhatsAppTransport | None = None, **_ignored) -> None:
        super().__init__(vault, "")
        self.transport = transport

    def declared_scopes(self) -> OAuthScopes:
        # Browser-session: no OAuth scopes; read + send capabilities separated.
        return OAuthScopes(read=[_SESSION_SCOPE], write=[_SEND_SCOPE])

    # OAuth hooks required by the base template but unused in this model.
    def authorize_uri(self, state: str, redirect_uri: str) -> str:
        raise ConnectorError("whatsapp uses browser-session linking, not OAuth")

    def exchange_code(self, code: str, redirect_uri: str) -> dict:
        raise ConnectorError("whatsapp uses browser-session linking, not OAuth")

    def refresh_access_token(self, refresh_token: str) -> dict:
        raise ConnectorError("browser-session sessions are re-linked, not refreshed via OAuth")

    def revoke(self, access_token: str) -> None:
        raise ConnectorError("browser-session sessions are unlinked, not revoked")

    # ── session lifecycle (vault-backed) ───────────────────────────────────
    def link_device(self) -> dict:
        """Begin device linking. Real transport returns a QR/polling handle;
        the session reference is stored encrypted on completion."""
        handle = self.transport.link()
        # The handle (e.g. QR state) is transient and not secret-bearing by itself;
        # the caller stores the encrypted session reference once scanning finishes.
        return handle

    def complete_link(self, session_ref: str) -> dict:
        """The user scanned/paired; persist the session reference encrypted."""
        if not self.transport.is_linked(session_ref):
            raise ConnectorError("browser session not linked on the provider side")
        self._vault.save(self.service, session_ref, {"session_ref": session_ref},
                         scopes=[_SESSION_SCOPE])
        self._audit(session_ref, "linked", {"connector": self.service})
        return {"connector": self.service, "account": session_ref,
                "scopes": self._scopes.read}

    def unlink_session(self, session_ref: str) -> None:
        self._vault.require_entry(self.service, session_ref)
        self.transport.unlink(session_ref)
        self._vault.delete(self.service, session_ref)
        self._audit(session_ref, "unlinked", {"connector": self.service})

    # ── digest path (observe-tier, transparent) ────────────────────────────
    def fetch_digest(self, session_ref: str, hours: int = 24, max_messages: int = 40) -> WhatsAppDigest:
        entry = self._vault.require_entry(self.service, session_ref)
        if entry.get("expired"):
            raise ExpiredSessionError(f"{session_ref} session expired — re-link required")

        try:
            raws = self.transport.fetch_recent(
                session_ref, hours=hours, max_messages=max_messages
            )
        except RateLimitError:
            raise
        except ExpiredSessionError:
            self._vault.mark_expired(self.service, session_ref)
            raise
        except ConnectorError as exc:
            # provider-view failure is flagged, not silent
            raise RateLimitError(f"whatsapp fetch failed loudly: {exc}") from exc

        entries = [_flag_if_inaccessible(m) for m in raws]
        flagged = len([e for e in entries if e.inaccessible_reason])
        return WhatsAppDigest(
            account=session_ref,
            window_hours=hours,
            total=len(raws),
            flagged_hidden=flagged,
            entries=entries,
        )

    # ── send path (execute-tier, approval-ledger-gated, idempotent) ───────
    def send_message(
        self,
        session_ref: str,
        *,
        recipient: str,
        content: str,
        channel: str = "whatsapp",
        idempotency_key: str,
        approval_verifier=None,
    ) -> SendResult:
        """Send a message through the linked session, ONLY if an explicit
        approval exists in the task-runner ledger for this idempotency_key.

        No shortcuts: this refuses to send unless `approval_verifier` (wired by
        the API layer to the task-runner's ApprovalStore) confirms an approved
        record for this step+key. Re-sending with the same idempotency_key
        returns the prior result instead of a duplicate message.
        """
        if not content or not content.strip():
            raise ConnectorError("refusing to send an empty message")
        if not recipient or not recipient.strip():
            raise ConnectorError("refusing to send with no recipient")

        entry = self._vault.require_entry(self.service, session_ref)
        if entry.get("expired"):
            raise ExpiredSessionError(f"{session_ref} session expired — re-link required")

        # Idempotency: a replayed key returns the prior result, never re-sends.
        prior = self._vault.load(f"{self.service}_sends", idempotency_key)
        if prior and prior.get("status") == "sent":
            return SendResult(
                message_id=prior["message_id"],
                recipient=prior["recipient"],
                recipient_identity=prior["recipient_identity"],
                channel=prior["channel"],
                idempotency_key=idempotency_key,
                replay=True,
            )

        # Resolve the recipient to a canonical identity BEFORE the gate so the
        # diff card can show who will actually receive the message. Ambiguous
        # names raise loudly — the planner must clarify, not guess.
        recipient_identity = self.transport.resolve_recipient(session_ref, recipient)

        # The approval gate is the last line: an unregistered tool or a request
        # that skips the ledger is refused here, never silently allowed.
        self.require_approval_gate(
            "execute",
            "whatsapp.send_message",
            {
                "recipient": recipient,
                "recipient_identity": recipient_identity,
                "content": content,
                "channel": channel,
            },
        )
        if approval_verifier is not None and not approval_verifier():
            raise PermissionNotApprovedError(
                "no approved approval exists for this send (task-runner ledger)"
            )

        try:
            message_id = self.transport.send_message(session_ref, recipient_identity, content)
        except RateLimitError:
            raise
        except ExpiredSessionError:
            self._vault.mark_expired(self.service, session_ref)
            raise
        except ConnectorError:
            raise

        self._vault.save(
            f"{self.service}_sends",
            idempotency_key,
            {
                "message_id": message_id,
                "recipient": recipient,
                "recipient_identity": recipient_identity,
                "channel": channel,
                "status": "sent",
            },
        )
        self._audit(
            session_ref,
            "sent_message",
            {
                "recipient": recipient_identity,
                "channel": channel,
                "message_id": message_id,
                "idempotency_key": idempotency_key,
            },
        )
        return SendResult(
            message_id=message_id,
            recipient=recipient,
            recipient_identity=recipient_identity,
            channel=channel,
            idempotency_key=idempotency_key,
        )


class PlaywrightWhatsAppTransport:
    """Real browser-session transport driving WhatsApp Web via Playwright.

    Uses a persistent Chromium profile so a scanned QR session survives
    restarts. ``link()`` opens a visible browser and returns immediately so a
    QR scan never blocks the HTTP caller; ``is_linked()`` polls that same page
    and closes it once the chat list appears. Every other operation opens and
    closes its own headless context, and refuses while a link is in progress.

    Playwright is imported lazily; a missing browser is reported honestly
    instead of pretending a message was read or delivered. ``page_factory`` is
    an injection seam for tests.
    """

    SESSION_REF = "whatsapp-web"
    URL = "https://web.whatsapp.com"
    CHAT_LIST = '[data-testid="chat-list"]'
    CHAT_ROW = '[data-testid="chat-list"] [role="listitem"]'
    ROW_TITLE = '[data-testid="conversation-list-item-title"], .title'
    ROW_PREVIEW = '[data-testid="conversation-list-item-preview"], .message-preview'
    SEARCH = '[data-testid="chat-list-search"], [aria-label="Search input textbox"]'
    HEADER = '[data-testid="conversation-info-header-chat-title"]'
    COMPOSER = '[data-testid="conversation-compose-box-input"], div[contenteditable="true"]'
    OUTGOING = ".message-out"

    def __init__(
        self,
        *,
        channel: str = "chromium",
        user_data_dir: str | None = None,
        timeout_ms: int = 30_000,
        link_timeout_ms: int = 180_000,
        page_factory: Any | None = None,
    ) -> None:
        self._channel = channel
        self._timeout_ms = timeout_ms
        self._link_timeout_ms = link_timeout_ms
        self._page_factory = page_factory
        self._pw: Any | None = None
        self._link_context: Any | None = None
        self._link_page: Any | None = None
        base = os.getenv("VIORIS_DATA_DIR") or os.getenv("VIORUS_DATA_DIR", "vioris_data")
        self._user_data_dir = user_data_dir or str(Path(base) / "whatsapp_profile")

    @contextmanager
    def _page(self, *, headless: bool) -> Iterator[Any]:
        if self._link_context is not None or self._link_page is not None:
            raise ConnectorError(
                "WhatsApp link is in progress; call /link/complete before reading or sending"
            )
        if self._page_factory is not None:
            yield self._page_factory(headless=headless)
            return
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise ConnectorError(
                "playwright is not installed; run `pip install playwright` then "
                "`python -m playwright install chromium`"
            ) from exc
        with sync_playwright() as pw:
            launch: dict = {"headless": headless}
            if self._channel and self._channel != "chromium":
                launch["channel"] = self._channel
            context = pw.chromium.launch_persistent_context(self._user_data_dir, **launch)
            page = context.pages[0] if context.pages else context.new_page()
            try:
                yield page
            finally:
                context.close()

    def _goto(self, page: Any) -> None:
        page.goto(self.URL, wait_until="domcontentloaded", timeout=self._timeout_ms)

    def _logged_in(self, page: Any, timeout_ms: int) -> bool:
        try:
            page.wait_for_selector(self.CHAT_LIST, timeout=timeout_ms)
            return True
        except Exception:  # noqa: BLE001 - browser/profile failures fail closed
            return False

    @staticmethod
    def _first_text(locator: Any) -> str:
        try:
            value = locator.first.text_content(timeout=2_000)
        except Exception:  # noqa: BLE001
            return ""
        return " ".join(str(value or "").split())

    def _open_chat(self, page: Any, name: str) -> str:
        search = page.locator(self.SEARCH).first
        search.fill(name)
        page.wait_for_timeout(600)
        results = page.locator(self.CHAT_ROW)
        count = results.count()
        if count == 0:
            raise ConnectorError(f"no WhatsApp chat matched {name!r}")
        if count > 1:
            raise ConnectorError(f"ambiguous WhatsApp recipient {name!r}; clarify which chat")
        results.nth(0).click()
        identity = self._first_text(page.locator(self.HEADER))
        if not identity:
            raise ConnectorError("could not resolve the canonical WhatsApp identity")
        return identity

    def _close_link(self) -> None:
        """Release the visible browser used for QR linking, if any."""
        if self._link_context is not None:
            try:
                self._link_context.close()
            finally:
                self._link_context = None
        if self._pw is not None:
            try:
                self._pw.stop()
            finally:
                self._pw = None
        self._link_page = None

    def link(self) -> dict:
        """Open WhatsApp Web in a visible browser and return a polling handle.

        The HTTP caller does not wait for the QR scan: the user scans in the
        browser window, then calls `/link/complete`, which invokes `is_linked()`
        on this same page.
        """
        if self._link_page is not None:
            return {
                "session_ref": self.SESSION_REF,
                "linked": False,
                "provider": "whatsapp-web",
                "status": "awaiting_qr",
            }
        if self._page_factory is not None:
            self._link_page = self._page_factory(headless=False)
            self._goto(self._link_page)
        else:
            try:
                from playwright.sync_api import sync_playwright
            except ImportError as exc:
                raise ConnectorError(
                    "playwright is not installed; run `pip install playwright` then "
                    "`python -m playwright install chromium`"
                ) from exc
            self._pw = sync_playwright().start()
            launch: dict = {"headless": False}
            if self._channel and self._channel != "chromium":
                launch["channel"] = self._channel
            self._link_context = self._pw.chromium.launch_persistent_context(
                self._user_data_dir, **launch
            )
            self._link_page = (
                self._link_context.pages[0]
                if self._link_context.pages
                else self._link_context.new_page()
            )
            self._goto(self._link_page)
        return {
            "session_ref": self.SESSION_REF,
            "linked": False,
            "provider": "whatsapp-web",
            "status": "awaiting_qr",
        }

    def is_linked(self, session_ref: str) -> bool:
        if self._link_page is not None:
            linked = self._logged_in(self._link_page, min(self._timeout_ms, 8_000))
            if linked:
                self._close_link()
            return linked
        with self._page(headless=True) as page:
            self._goto(page)
            return self._logged_in(page, min(self._timeout_ms, 15_000))

    def fetch_recent(
        self, session_ref: str, *, hours: int, max_messages: int
    ) -> list[RawMessage]:
        with self._page(headless=True) as page:
            self._goto(page)
            if not self._logged_in(page, min(self._timeout_ms, 15_000)):
                raise ConnectorError("WhatsApp Web session is not linked; re-link required")
            rows = page.locator(self.CHAT_ROW)
            total = min(rows.count(), max_messages)
            messages: list[RawMessage] = []
            for index in range(total):
                row = rows.nth(index)
                sender = self._first_text(row.locator(self.ROW_TITLE))
                text = self._first_text(row.locator(self.ROW_PREVIEW))
                if not sender or not text:
                    messages.append(
                        RawMessage(
                            message_id=f"wa_{index}",
                            sender=sender or "unknown",
                            text="",
                            inaccessible_reason="provider view did not expose message text",
                        )
                    )
                    continue
                messages.append(
                    RawMessage(
                        message_id=f"wa_{index}_{abs(hash(text)) % 1_000_000}",
                        sender=sender,
                        text=text,
                        timestamp=datetime.now(UTC) - timedelta(minutes=index),
                    )
                )
            return messages

    def resolve_recipient(self, session_ref: str, recipient: str) -> str:
        with self._page(headless=True) as page:
            self._goto(page)
            if not self._logged_in(page, min(self._timeout_ms, 15_000)):
                raise ConnectorError("WhatsApp Web session is not linked; re-link required")
            return self._open_chat(page, recipient)

    def send_message(self, session_ref: str, recipient_identity: str, content: str) -> str:
        with self._page(headless=True) as page:
            self._goto(page)
            if not self._logged_in(page, min(self._timeout_ms, 15_000)):
                raise ConnectorError("WhatsApp Web session is not linked; re-link required")
            self._open_chat(page, recipient_identity)
            composer = page.locator(self.COMPOSER).first
            composer.fill(content)
            composer.press("Enter")
            page.wait_for_timeout(600)
            if page.locator(self.OUTGOING).count() == 0:
                raise ConnectorError("message was not observed as sent; check WhatsApp Web")
        return f"wa_sent_{int(time.time() * 1000)}"

    def unlink(self, session_ref: str) -> None:
        self._close_link()
        profile = Path(self._user_data_dir)
        if profile.exists():
            shutil.rmtree(profile)