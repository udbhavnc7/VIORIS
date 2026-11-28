"""Tests for the real Playwright WhatsApp Web transport using an injected page.

No browser is launched here; the fake page exercises the same selector flow the
production transport uses, so failures and accessibility flags are covered
without a live WhatsApp account.
"""

from __future__ import annotations

import pytest

from integrations.base import ConnectorError
from integrations.whatsapp.connector import PlaywrightWhatsAppTransport


class FakeLocator:
    def __init__(self, texts: list[str] | None = None) -> None:
        self._texts = list(texts or [])
        self.filled: str | None = None
        self.pressed: str | None = None
        self.clicked = False

    @property
    def first(self) -> FakeLocator:
        return self

    def nth(self, index: int) -> FakeLocator:
        return self if index == 0 and self._texts else FakeLocator()

    def count(self) -> int:
        return len(self._texts)

    def text_content(self, timeout: int | None = None) -> str | None:
        return self._texts[0] if self._texts else None

    def click(self, **_: object) -> None:
        self.clicked = True

    def fill(self, text: str) -> None:
        self.filled = text

    def press(self, key: str) -> None:
        self.pressed = key


class FakeRow:
    def __init__(self, title: str, preview: str) -> None:
        self.title = title
        self.preview = preview
        self.clicked = False

    def click(self, **_: object) -> None:
        self.clicked = True

    def locator(self, selector: str) -> FakeLocator:
        if "title" in selector:
            return FakeLocator([self.title] if self.title else [])
        if "preview" in selector:
            return FakeLocator([self.preview] if self.preview else [])
        return FakeLocator()


class FakeRows:
    def __init__(self, rows: list[FakeRow]) -> None:
        self._rows = rows

    def count(self) -> int:
        return len(self._rows)

    def nth(self, index: int) -> FakeRow:
        return self._rows[index]

    @property
    def first(self) -> FakeRow:
        return self._rows[0]


class FakePage:
    def __init__(
        self,
        *,
        rows: list[tuple[str, str]] | None = None,
        logged_in: bool = True,
        header: str = "Disha",
        outgoing: int = 1,
    ) -> None:
        self.rows = [FakeRow(t, p) for t, p in (rows or [("Disha", "Can you send the file?")])]
        self.logged_in = logged_in
        self.header = header
        self.outgoing = outgoing
        self.goto_calls: list[str] = []
        self.search = FakeLocator()
        self.composer = FakeLocator()

    def goto(self, url: str, **_: object) -> None:
        self.goto_calls.append(url)

    def wait_for_selector(self, selector: str, timeout: int | None = None) -> None:
        if not self.logged_in:
            raise RuntimeError("simulated timeout: QR code not scanned")
        assert selector == PlaywrightWhatsAppTransport.CHAT_LIST

    def wait_for_timeout(self, _: int) -> None:
        return None

    def locator(self, selector: str) -> FakeLocator | FakeRows:
        if "listitem" in selector:
            return FakeRows(self.rows)
        if "chat-list-search" in selector or "Search input" in selector:
            return self.search
        if "conversation-info-header" in selector:
            return FakeLocator([self.header])
        if "conversation-compose-box-input" in selector or "contenteditable" in selector:
            return self.composer
        if "message-out" in selector:
            return FakeLocator(["sent"] * self.outgoing)
        return FakeLocator()


def _transport(page: FakePage) -> PlaywrightWhatsAppTransport:
    return PlaywrightWhatsAppTransport(
        user_data_dir="unused-profile",
        page_factory=lambda *, headless: page,
    )


def test_link_returns_a_waiting_handle_without_blocking_on_the_qr_scan() -> None:
    page = FakePage(logged_in=False)
    result = _transport(page).link()
    assert result == {
        "session_ref": "whatsapp-web",
        "linked": False,
        "provider": "whatsapp-web",
        "status": "awaiting_qr",
    }
    assert page.goto_calls == ["https://web.whatsapp.com"]


def test_is_linked_polls_the_open_browser_until_the_qr_scan_finishes() -> None:
    page = FakePage(logged_in=False)
    transport = _transport(page)
    transport.link()
    assert transport.is_linked("whatsapp-web") is False
    page.logged_in = True
    assert transport.is_linked("whatsapp-web") is True


def test_is_linked_reflects_the_provider_view() -> None:
    assert _transport(FakePage()).is_linked("whatsapp-web") is True
    assert _transport(FakePage(logged_in=False)).is_linked("whatsapp-web") is False


def test_fetch_recent_flags_rows_without_exposed_text() -> None:
    page = FakePage(rows=[("Disha", "Can you send the file?"), ("Mom", "")])
    messages = _transport(page).fetch_recent("whatsapp-web", hours=24, max_messages=10)
    assert len(messages) == 2
    assert messages[0].sender == "Disha"
    assert "send" in messages[0].text
    assert messages[1].inaccessible_reason == "provider view did not expose message text"
    assert messages[1].text == ""


def test_resolve_recipient_refuses_ambiguous_matches() -> None:
    page = FakePage(rows=[("Disha A", "hi"), ("Disha B", "yo")])
    with pytest.raises(ConnectorError, match="ambiguous"):
        _transport(page).resolve_recipient("whatsapp-web", "Disha")


def test_send_message_types_content_and_returns_a_message_id() -> None:
    page = FakePage()
    message_id = _transport(page).send_message("whatsapp-web", "Disha", "On my way")
    assert page.composer.filled == "On my way"
    assert page.composer.pressed == "Enter"
    assert message_id.startswith("wa_sent_")


def test_send_message_refuses_when_no_outgoing_bubble_appears() -> None:
    page = FakePage(outgoing=0)
    with pytest.raises(ConnectorError, match="not observed as sent"):
        _transport(page).send_message("whatsapp-web", "Disha", "On my way")


def test_unlink_removes_the_persistent_profile(tmp_path) -> None:
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "state.json").write_text("{}", encoding="utf-8")
    transport = PlaywrightWhatsAppTransport(user_data_dir=str(profile))
    transport.unlink("whatsapp-web")
    assert not profile.exists()
