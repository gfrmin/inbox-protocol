"""The client (src/inbox_protocol.py) on its own, with no server: what it checks before the
wire, the ids it makes, what it sends, and what it makes of each answer. An inbox is tested
where it lives, and its own tests drive it with this client.

The client is imported as installed, so these tests also show that the package installs it.
"""

from __future__ import annotations

import http.client
import io
import json
import re
import tomllib
import urllib.error
from pathlib import Path

import pytest

import inbox_protocol as inbox

ROOT = Path(__file__).resolve().parent.parent

ASK = {
    "title": "Send the reply to Chan?",
    "body": "Hello Mr Chan,\nYour report is attached.",
    "link": "https://agent.example/drafts/12",
    "options": [{"id": "send", "label": "Send"}, {"id": "reject", "label": "Reject"}],
    "urgent": True,
    "expires": "2026-12-07T09:00:00Z",
    "hold": 120,
}


class Wire:
    """In place of the network: what was asked, and the answers to give in turn."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, request, timeout):
        body = json.loads(request.data) if request.data else None
        self.asked.append((request.get_method(), request.full_url, body, timeout))
        self.headers = dict(request.header_items())
        status, said = self.answers.pop(0)
        if isinstance(said, Exception):
            raise said
        raw = said if isinstance(said, bytes) else json.dumps(said).encode()
        if status >= 300:
            raise urllib.error.HTTPError(request.full_url, status, "no", {}, io.BytesIO(raw))
        return io.BytesIO(raw)


def client(*answers):
    made = inbox.Inbox("https://inbox.example:6170/", "tok-3f9a")
    made.open = Wire(*answers)
    return made


# --- the document and the client say the same numbers --------------------------------------


def test_the_limits_are_the_protocols():
    text = (ROOT / "PROTOCOL.md").read_text()
    (block,) = re.findall(r"### Limits, as data\n.*?```json\n(.*?)```", text, re.S)
    assert json.loads(block) == inbox.LIMITS
    assert f"1 to {inbox.LIMITS['id']} characters of `A-Z a-z 0-9 . _ : -`" in text
    assert "the first a letter or a digit" in text
    assert inbox.ID_RE.pattern == r"[A-Za-z0-9][A-Za-z0-9._:-]{0,119}"
    assert "# The inbox protocol, version 1\n" in text and inbox.VERSION.startswith("1.")


def test_the_version_is_the_packages():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["version"] == inbox.VERSION
    assert project["dependencies"] == []


# --- an item, before the wire ---------------------------------------------------------------


def test_an_item_is_sent_without_what_is_only_a_default():
    assert inbox.checked({"title": "Backup failed"}) == {"title": "Backup failed"}
    spelled = {"title": "Backup failed", **inbox.DEFAULTS}
    assert inbox.checked(spelled) == {"title": "Backup failed"}
    assert inbox.checked(ASK) == ASK


@pytest.mark.parametrize(
    "wrong",
    [
        {},
        {"title": ""},
        {"title": "x" * 121},
        {"title": "two\nlines"},
        {"title": "a\x00b"},
        {"title": 7},
        {"title": "t", "body": "x" * 3001},
        {"title": "t", "body": "a\vb"},
        {"title": "t\tu"},
        {"title": "   "},
        {"title": "\u3000\u00a0"},
        {"title": "\u200c\u200d"},
        {"title": "\u0301"},
        {"title": "t", "options": [{"id": "a", "label": "\u200d "}]},
        {"title": "t", "link": "http://box.example/"},
        {"title": "t", "link": "https://box.example/a b"},
        {"title": "t", "link": "https://" + "x" * 300},
        {"title": "t", "options": [{"id": f"o{n}", "label": "L"} for n in range(5)]},
        {"title": "t", "options": [{"id": "a", "label": "L"}, {"id": "a", "label": "M"}]},
        {"title": "t", "options": [{"id": "Send", "label": "L"}]},
        {"title": "t", "options": [{"id": "a" * 25, "label": "L"}]},
        {"title": "t", "options": [{"id": "a", "label": ""}]},
        {"title": "t", "options": [{"id": "a", "label": "x" * 25}]},
        {"title": "t", "options": [{"id": "a", "label": "L", "style": "danger"}]},
        {"title": "t", "options": "send"},
        {"title": "t", "urgent": 1},
        {"title": "t", "hold": -1},
        {"title": "t", "hold": 3601},
        {"title": "t", "hold": True},
        {"title": "t", "hold": 1.5},
        {"title": "t", "expires": "2026-12-07"},
        {"title": "t", "expires": "2026-12-7T9:00:00Z"},
        {"title": "t", "expires": "2026-13-07T09:00:00Z"},
        {"title": "t", "expires": "2026-12-07T09:00:00+08:00"},
        {"title": "t", "expires": 1796374800},
        {"title": "t", "kind": "ask"},
        {"title": "t", "text": {"label": "Rewrite as"}},
        {"title": "t", "options": [{"id": "a", "label": "L", "text": "words"}]},
        {"title": "t", "options": [{"id": "a", "label": "L", "text": {}}]},
        {"title": "t", "options": [{"id": "a", "label": "L", "text": {"prefill": "x", "max": 9}}]},
        {"title": "t", "options": [{"id": "a", "label": "L", "text": {"prefill": "x" * 3001}}]},
        {"title": "t", "options": [{"id": "a", "label": "L", "text": {"prefill": "a\x00b"}}]},
        {"title": "t", "options": [{"id": "a", "label": "L", "text": {"prefill": "a\u202eb"}}]},
        {"title": "t", "options": [{"id": "a", "label": "L", "text": {"prefill": 7}}]},
        {
            "title": "t",
            "options": [
                {"id": "a", "label": "L", "text": {"prefill": ""}},
                {"id": "b", "label": "M", "text": {"prefill": ""}},
            ],
        },
        ["title"],
    ],
)
def test_what_the_inbox_would_refuse_is_said_before_the_wire(wrong):
    with pytest.raises(ValueError):
        inbox.checked(wrong)
    made = client()
    with pytest.raises(ValueError):
        made.put("a-1", wrong)
    assert made.open.asked == []


def test_the_edges_of_each_limit_are_allowed():
    most = {
        "title": "x" * 120,
        "body": "ב" * 3000,
        "link": "https://" + "x" * 292,
        "options": [{"id": "a" * 24, "label": "x" * 24}]
        + [{"id": f"o{n}", "label": "L"} for n in range(3)],
        "hold": 3600,
    }
    assert inbox.checked(most) == most
    assert inbox.checked({"title": "t", "body": "one\n\ntwo"})["body"] == "one\n\ntwo"


@pytest.mark.parametrize("prefill", ["", "ב" * 3000, "Dear Ms Wong,\r\n\n\tThank you."])
def test_one_option_may_carry_a_text_box_with_any_prefill_that_fits(prefill):
    rewrite = {"id": "rewrite", "label": "Rewrite as", "text": {"prefill": prefill}}
    ask = ASK | {"options": [*ASK["options"], rewrite]}
    assert inbox.checked(ask) == ask


def test_plain_makes_text_an_item_may_carry():
    assert inbox.plain("  a\x00b\tc \n d  ", 120) == "a b c d"
    assert inbox.plain("one  \n\n two\x07", 1500, lines=True) == "one\n\ntwo"
    assert inbox.plain("x" * 130, 120) == "x" * 119 + "…"
    for text, lines in (("a‍b", False), ("line\nline", True), ("x" * 5000, True)):
        limit = inbox.LIMITS["body" if lines else "title"]
        key = "body" if lines else "title"
        assert inbox.checked({"title": "t", key: inbox.plain(text, limit, lines)})


@pytest.mark.parametrize(
    "text",
    [
        "👨\u200d👩\u200d👧 joined",
        "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",  # Persian, with a ZWNJ
        "😀" * 120,
        "שלום, world",
        "10\u00a0kg at 2:02\u202fPM",
        "\u3000a",
    ],
)
def test_text_that_fits(text):
    assert inbox.checked({"title": text}) == {"title": text}


@pytest.mark.parametrize("body", ["a\r\nb", "a\tb", "one\n\ntwo\n"])
def test_a_body_keeps_its_line_ends_and_tabs(body):
    assert inbox.checked({"title": "t", "body": body}) == {"title": "t", "body": body}
    with pytest.raises(ValueError):
        inbox.checked({"title": body})


@pytest.mark.parametrize(
    "text",
    [
        "a\u202eb",
        "a\u2066b\u2069",
        "\u0378 unassigned in every version",
        "Limit \u200f300 \u2192 3000",
        "\u05e9\u05dc\u05d5\u05dd\u200f",  # Hebrew ending in a right-to-left mark
        "a\u061cb",
        "a\u200bb",
        "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f",
        "a\u2028b",
        "a\ue000b",
        "a\x7fb",
        "a\rb",
        "😀" * 121,
    ],
)
def test_text_that_does_not_fit_is_refused_and_plain_makes_it_fit(text):
    with pytest.raises(ValueError):
        inbox.checked({"title": text})
    assert inbox.checked({"title": inbox.plain(text, inbox.LIMITS["title"])})


@pytest.mark.parametrize("text", ["", "   ", "\u200b", "\u200f", "\u200c\u0301", "\x00\t"])
def test_plain_gives_nothing_for_text_that_would_show_nothing(text):
    assert inbox.plain(text, 120) == ""
    title = inbox.plain(text, 120) or "(no subject)"
    assert inbox.checked({"title": title}) == {"title": "(no subject)"}


def test_plain_keeps_joiners_and_line_ends_where_they_fit():
    assert inbox.plain("a\u202eb\u00a0c", 120) == "a b c"
    assert inbox.plain("👨\u200d👩", 120) == "👨\u200d👩"
    assert inbox.plain("one\r\ntwo", 1500, lines=True) == "one\ntwo"


# --- ids ----------------------------------------------------------------------------------------


def test_an_id_made_from_the_content_changes_with_it_and_with_nothing_else():
    name = inbox.ident("draft", ASK)
    assert re.fullmatch(r"draft\.[0-9a-f]{16}", name) and inbox.ID_RE.fullmatch(name)
    reordered = dict(reversed(list(ASK.items())))
    assert inbox.ident("draft", reordered) == name
    assert inbox.ident("draft", {"title": "t", **inbox.DEFAULTS}) == inbox.ident(
        "draft", {"title": "t"}
    )
    for field, other in (
        ("title", "Send the reply to Chan!"),
        ("body", "Hello Mr Chan,\nYour report is attached"),
        ("link", "https://agent.example/drafts/13"),
        ("options", list(reversed(ASK["options"]))),
        ("options", [{"id": "send", "label": "Send now"}, ASK["options"][1]]),
        ("options", [{"id": "send", "label": "Send", "text": {"prefill": ""}}, ASK["options"][1]]),
        ("urgent", False),
        ("expires", "2026-12-07T09:00:01Z"),
        ("hold", 121),
    ):
        assert inbox.ident("draft", ASK | {field: other}) != name, field
    assert inbox.ident("find", ASK) != name


def test_an_id_that_is_no_id_is_not_made_or_sent():
    with pytest.raises(ValueError):
        inbox.ident("a b", ASK)
    with pytest.raises(ValueError):
        inbox.ident("-a", ASK)
    with pytest.raises(ValueError):
        inbox.ident("x" * 104, ASK)
    made = client()
    for name in ("", ".", "..", "-a", ":a", "a b", "a/b", "ב", "x" * 121):
        with pytest.raises(ValueError):
            made.put(name, {"title": "t"})
    assert made.open.asked == []


def test_sync_puts_what_is_wanted_and_withdraws_what_is_not():
    wanted = {"a": {}, "b": {}, "c": {}}
    showing = {"b": "open", "c": "answered", "d": "open", "e": "answered"}
    assert inbox.sync(wanted, showing) == (["a"], ["d", "e"])
    assert inbox.sync([], []) == ([], [])
    assert inbox.sync(["a"], ["a"]) == ([], [])


# --- the calls ----------------------------------------------------------------------------------


def test_an_expiry_too_far_ahead_is_said_before_the_wire_and_one_past_is_sent():
    from datetime import UTC, datetime, timedelta

    def at(days):
        return (datetime.now(UTC) + timedelta(days=days)).strftime(inbox.EXPIRES)

    far = {"title": "t", "expires": at(31)}
    assert inbox.ident("a", far)  # the id stays a function of the content alone
    made = client((200, {"state": "open"}), (200, {"state": "expired"}))
    with pytest.raises(ValueError):
        made.put("a", far)
    assert made.open.asked == []
    assert made.put("b", {"title": "t", "expires": at(29)}) == "open"
    assert made.put("c", {"title": "t", "expires": "2001-01-01T00:00:00Z"}) == "expired"


def test_put_sends_the_item_and_answers_its_state():
    made = client((200, {"state": "open"}), (200, {"state": "taken"}))
    assert made.put("draft.12:a_b-c", ASK) == "open"
    method, url, body, timeout = made.open.asked[0]
    assert (method, url) == ("PUT", "https://inbox.example:6170/v1/items/draft.12%3Aa_b-c")
    assert body == ASK and timeout == 20.0
    assert made.open.headers["Authorization"] == "Bearer tok-3f9a"
    assert made.open.headers["Content-type"] == "application/json"
    assert made.put("draft.12:a_b-c", {"title": "t", "hold": 0}) == "taken"
    assert made.open.asked[1][2] == {"title": "t"}


def test_other_content_under_an_id_is_refused_with_the_items_state():
    made = client((409, {"error": "other content under this id", "state": "open"}))
    with pytest.raises(inbox.Refused) as no:
        made.put("a-1", {"title": "t"})
    assert (no.value.status, no.value.state) == (409, "open")
    assert "other content" in str(no.value)


def test_items_are_the_ids_and_states_of_what_is_not_closed():
    showing = [{"id": "a", "state": "open"}, {"id": "b", "state": "answered"}]
    made = client((200, {"items": showing}), (200, {"items": []}))
    assert made.items() == {"a": "open", "b": "answered"}
    assert made.open.asked[0][:3] == ("GET", "https://inbox.example:6170/v1/items", None)
    assert made.items() == {}


def test_withdraw_answers_the_state_and_none_for_what_the_inbox_never_had():
    made = client((200, {"state": "withdrawn"}), (200, {"state": "taken"}), (404, {"error": "no"}))
    assert made.withdraw("a") == "withdrawn"
    assert made.open.asked[0][:2] == ("DELETE", "https://inbox.example:6170/v1/items/a")
    assert made.withdraw("a") == "taken"
    assert made.withdraw("never") is None


def test_answers_wait_no_longer_than_the_protocol_allows():
    one = {"id": "a", "option": "send", "at": "2026-12-04T14:02:11Z"}
    made = client((200, {"answers": [one]}), (200, {"answers": []}), (200, {"answers": []}))
    assert made.answers() == [one]
    assert made.open.asked[0][1] == "https://inbox.example:6170/v1/answers"
    assert made.answers(wait=50) == []
    assert made.open.asked[1][1].endswith("/v1/answers?wait=50") and made.open.asked[1][3] == 70.0
    made.answers(wait=600)
    assert made.open.asked[2][1].endswith("?wait=55") and made.open.asked[2][3] == 75.0


def test_took_says_what_was_done_in_one_line_that_fits():
    made = client((200, {"state": "taken"}), (200, {"state": "taken"}), (200, {"state": "taken"}))
    made.took("a", "sent 14:02")
    assert made.open.asked[0][:3] == (
        "POST",
        "https://inbox.example:6170/v1/answers/a",
        {"result": "sent 14:02"},
    )
    made.took("a")
    assert made.open.asked[1][2] == {}
    made.took("a", "not sent:\nthe draft changed " + "x" * 300)
    said = made.open.asked[2][2]["result"]
    assert len(said) == 200 and "\n" not in said and said.endswith("…")


def test_taking_what_the_inbox_no_longer_holds_as_answered_is_let_go():
    made = client((404, {"error": "nothing here"}), (409, {"error": "not answered"}))
    made.took("gone")
    made.took("withdrawn-since")
    assert len(made.open.asked) == 2


# --- when it goes wrong -------------------------------------------------------------------------


@pytest.mark.parametrize("status", [408, 425, 429, 500, 502, 503, 504])
def test_the_inboxs_own_trouble_is_try_again_later(status):
    made = client((status, {"error": "busy"}))
    with pytest.raises(inbox.Unwell):
        made.answers()


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 413])
def test_what_was_asked_wrongly_is_never(status):
    made = client((status, {"error": "no"}))
    with pytest.raises(inbox.Refused) as no:
        made.put("a", {"title": "t"})
    assert no.value.status == status and no.value.state is None


@pytest.mark.parametrize(
    "said",
    [
        TimeoutError(),
        ConnectionResetError(),
        OSError("no route"),
        http.client.IncompleteRead(b"{"),
        http.client.BadStatusLine("HTTP/9"),
        b"<html>",
        b"[" * 100_000,
        b"[]",
        b'"open"',
    ],
)
def test_no_answer_or_one_that_is_no_object_is_try_again_later(said):
    made = client((200, said))
    with pytest.raises(inbox.Unwell):
        made.items()


@pytest.mark.parametrize(
    "found",
    [{}, {"state": None}, {"state": "Open"}, {"state": "gone"}, {"state": []}, {"state": {}}],
)
def test_a_put_or_withdrawal_answered_with_no_state_is_try_again_later(found):
    with pytest.raises(inbox.Unwell):
        client((200, found)).put("a", {"title": "t"})
    with pytest.raises(inbox.Unwell):
        client((200, found)).withdraw("a")


@pytest.mark.parametrize(
    "words",
    [
        "Dear Ms Wong,\n\nYes, from Monday.",
        "ok",
        "\u0378 kept",
        "\u05e9\u05dc\u05d5\u05dd",
        "x" * 3000,
        "\u0897",  # unassigned on Unicode 15 (3.12), a combining mark on 16 (3.14): shows on one
        "x\U00013439",  # a format character new in Unicode 15: an older inbox saw it unassigned
    ],
)
def test_an_answers_words_are_handed_on_as_the_owner_left_them(words):
    """What shows, and what a version has assigned, is the inbox's check (PROTOCOL.md): an
    answer an inbox on any version let through is never refused here for it."""
    one = {"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": words}
    assert client((200, {"answers": [one]})).answers() == [one]


@pytest.mark.parametrize(
    "found",
    [
        {"answers": None},
        {"answers": [{"id": "a", "option": "send"}]},
        {"answers": [{"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": 7}]},
        {"answers": [{"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": ""}]},
        {
            "answers": [
                {"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": "a\x00"}
            ]
        },
        {
            "answers": [
                {"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": "3\u202e00"}
            ]
        },
        {
            "answers": [
                {"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": "a\u2066b"}
            ]
        },
        {
            "answers": [
                {"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": "a\u200fb"}
            ]
        },
        {
            "answers": [
                {"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": "a\ue000"}
            ]
        },
        {
            "answers": [
                {"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": "a\u2028b"}
            ]
        },
        {
            "answers": [
                {"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": "a\ud800"}
            ]
        },
        {
            "answers": [
                {"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": "a\x85b"}
            ]
        },
        {
            "answers": [
                {"id": "a", "option": "rewrite", "at": "2026-12-04T14:02:11Z", "text": "x" * 3001}
            ]
        },
        {"answers": [{"id": "a", "option": 1, "at": "2026-12-04T14:02:11Z"}]},
        {"answers": ["a"]},
        {},
    ],
)
def test_answers_that_are_not_answers_are_not_acted_on(found):
    with pytest.raises(inbox.Unwell):
        client((200, found)).answers()


@pytest.mark.parametrize(
    "found",
    [
        {"items": [["a", "open"]]},
        {"items": [{"id": "a"}]},
        {"items": [{"id": 1, "state": "open"}]},
        {"items": [{"id": "a", "state": "maybe"}]},
        {"items": [{"id": "a", "state": {}}]},
        {"items": [{"id": "a", "state": ["open"]}]},
        {"items": "a"},
        {},
    ],
)
def test_items_that_are_not_items_are_not_believed(found):
    with pytest.raises(inbox.Unwell):
        client((200, found)).items()


@pytest.mark.parametrize("said", [b"not json", b"[" * 100_000, b'["error"]'])
def test_a_refusal_with_no_reason_is_still_a_refusal(said):
    made = client((400, said))
    with pytest.raises(inbox.Refused) as no:
        made.put("a", {"title": "t"})
    assert "no reason given" in str(no.value)


@pytest.mark.parametrize("token", ["", "two words", "tok\nen", "tök", None])
def test_a_token_that_could_not_be_sent_is_said_at_once(token):
    with pytest.raises(ValueError):
        inbox.Inbox("https://inbox.example:6170", token)


def test_a_token_read_from_a_file_keeps_no_line_end():
    made = inbox.Inbox("https://inbox.example:6170", "tok-3f9a\n")
    made.open = Wire((200, {"items": []}))
    made.items()
    assert made.open.headers["Authorization"] == "Bearer tok-3f9a"


def test_the_inbox_is_asked_over_https_alone_and_a_token_follows_no_redirect():
    with pytest.raises(ValueError):
        inbox.Inbox("http://inbox.example:6170", "tok-3f9a")
    made = inbox.Inbox("https://inbox.example:6170", "tok-3f9a")
    handlers = [type(h).__name__ for h in made.open.__self__.handlers]
    assert "_Stay" in handlers and "HTTPRedirectHandler" not in handlers
    assert inbox._Stay().redirect_request(None, None, 302, "Found", {}, "https://x/") is None


def test_the_largest_item_fits_a_request_however_its_json_is_written():
    """Any JSON writer may escape every character: a code point beyond the first plane is then
    12 bytes (two \\u escapes). The largest item the protocol allows must still fit."""
    far = "\U0001f600"
    label = {"label": far * inbox.LIMITS["option_label"]}
    options = [{"id": f"{n}" * inbox.LIMITS["option_id"], **label} for n in range(4)]
    options[0]["text"] = {"prefill": far * inbox.LIMITS["text"]}
    largest = inbox.checked(
        {
            "title": far * inbox.LIMITS["title"],
            "body": far * inbox.LIMITS["body"],
            "link": "https://" + far * (inbox.LIMITS["link"] - 8),
            "options": options,
            "urgent": True,
            "expires": "2026-12-07T09:00:00Z",
            "hold": inbox.LIMITS["hold_max"],
        }
    )
    assert len(json.dumps(largest).encode()) <= inbox.LIMITS["request_bytes"]
    assert len(json.dumps(largest, ensure_ascii=False).encode()) <= inbox.LIMITS["request_bytes"]


def test_a_full_call_of_answers_fits_what_the_client_reads():
    """The inbox hands on at most LIMITS["answers"] in one call; at the most each can hold, with
    every character escaped, they still fit the client's read."""
    far = "\U0001f600"
    one = {
        "id": "x" * inbox.LIMITS["id"],
        "option": "a" * inbox.LIMITS["option_id"],
        "at": "2026-12-04T14:02:11Z",
        "text": far * inbox.LIMITS["text"],
    }
    full = {"answers": [one] * inbox.LIMITS["answers"]}
    assert len(json.dumps(full).encode()) <= inbox.RESPONSE_BYTES
