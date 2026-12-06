"""An agent's side of the inbox: PROTOCOL.md, version 1. Standard library only; it keeps nothing.

    inbox = Inbox("https://<inbox>", token)
    for answer in inbox.answers(wait=50):        # first: what the owner chose
        ...                                      # decide, record, act
        inbox.took(answer["id"], "sent 14:02")
    wanted = {ident("find", item): item for item in needs_you(world, record, now)}
    put, gone = sync(wanted, inbox.items())
    for name in put:
        inbox.put(name, wanted[name])
    for name in gone:
        inbox.withdraw(name)

`Unwell` is try again later. `Refused` is never, and says why. `ValueError` is an item the
inbox would refuse, said before anything is sent.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta

VERSION = "1.1.0"
LIMITS = {
    "id": 120,
    "title": 120,
    "body": 3000,
    "link": 300,
    "options": 4,
    "option_id": 24,
    "option_label": 24,
    "text": 3000,
    "hold_max": 3600,
    "hold_outward_min": 60,
    "expires_days": 30,
    "expires_slack": 3600,
    "result": 200,
    "wait_max": 55,
    "answers": 100,
    "request_bytes": 131072,
}
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,119}")
OPTION_RE = re.compile(r"[a-z0-9-]{1,24}")
TOKEN_RE = re.compile(r"[!-~]+")
STATES = frozenset({"open", "answered", "taken", "seen", "withdrawn", "expired"})
REFUSED = frozenset({"Cc", "Cf", "Cs", "Co", "Zl", "Zp"})  # Unicode general categories
STRICT = REFUSED | {"Cn"}  # the client refuses what its own Unicode version has not assigned
ALLOWED = frozenset({"\u200c", "\u200d"})  # the joiners
UNSEEN = frozenset({"Zs", "Mn", "Mc", "Me"})  # alone, these show nothing
IN_BODY = frozenset({"\n", "\r", "\t"})
RESPONSE_BYTES = 4_000_000  # the most of an answer read: holds a full call of answers
# What the owner's words may not hold, by a rule that reads the same on every Unicode version:
# these categories are fixed sets of code points, and the direction controls were all assigned
# by Unicode 6.3. Whatever else an inbox lets through, on its own version, is taken.
NEVER = frozenset({"Cc", "Cs", "Co", "Zl", "Zp"})
DIRECTION = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
EXPIRES = "%Y-%m-%dT%H:%M:%SZ"
EXPIRES_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
DEFAULTS = {"body": "", "link": None, "options": [], "urgent": False, "expires": None, "hold": 0}
AGAIN = frozenset({408, 425, 429})  # and 5xx: the inbox, and not what was asked of it


class Unwell(Exception):
    """The inbox did not answer, or not now: the same call again later is right."""


class Refused(Exception):
    """The inbox will not do this, now or later. `state` is the item's, when it said one."""

    def __init__(self, status: int, why: str, state: str | None = None) -> None:
        super().__init__(f"status {status}: {why}")
        self.status, self.state = status, state


def fits(c: str, lines: bool = False) -> bool:
    """A character this client lets an item's text hold (PROTOCOL.md, "An item"). Stricter
    than an inbox, which also allows code points unassigned in its own Unicode version: so
    whatever this client sends, an inbox on any version accepts."""
    if c in ALLOWED or (lines and c in IN_BODY):
        return True
    return unicodedata.category(c) not in STRICT


def visible(text: str) -> bool:
    """Whether the text shows anything: some character that is not a space, a joiner or a
    combining mark. A title and an option's label must."""
    return any(c not in ALLOWED and unicodedata.category(c) not in UNSEEN for c in text)


def plain(text: str, limit: int, lines: bool = False) -> str:
    """Text an item may carry, from any text: what does not fit becomes a space, runs of space
    become one, line ends stay only if `lines`, and it is cut to `limit` with its end marked.
    Text that would show nothing comes back as "": a title or label needs a fallback, as in
    `plain(subject, 120) or "(no subject)"`. Pass words from outside the agent through it."""
    kept = "".join(c if fits(c, lines) else " " for c in text)
    kept = "\n".join(" ".join(row.split()) for row in kept.split("\n")).strip()
    cut = kept if len(kept) <= limit else kept[: limit - 1].rstrip() + "…"
    return cut if visible(cut) else ""


def _text(value: object, what: str, limit: int, lines: bool = False, least: int = 1) -> str:
    whole = isinstance(value, str) and least <= len(value) <= limit
    if not whole or any(not fits(c, lines) for c in value):
        raise ValueError(f"{what}: {least} to {limit} characters, each one that fits")
    return value


def _option(value: object) -> dict:
    if not isinstance(value, Mapping) or set(value) - {"text"} != {"id", "label"}:
        raise ValueError("an option is an id and a label, and may carry text")
    if not isinstance(value["id"], str) or not OPTION_RE.fullmatch(value["id"]):
        raise ValueError("an option's id is 1 to 24 of a-z, 0-9 and -")
    label = _text(value["label"], "label", LIMITS["option_label"])
    if not visible(label):
        raise ValueError("label: something that shows")
    if "text" not in value:
        return {"id": value["id"], "label": label}
    box = value["text"]
    if not isinstance(box, Mapping) or set(box) != {"prefill"}:
        raise ValueError("an option's text is a prefill")
    prefill = _text(box["prefill"], "prefill", LIMITS["text"], lines=True, least=0)
    return {"id": value["id"], "label": label, "text": {"prefill": prefill}}


def _words(value: object) -> bool:
    """Whether an answer's text is what an inbox may hand on. The inbox checks the owner's words
    by the rule for a body, on its own Unicode version; this checks only what reads the same on
    every version (`NEVER`, `DIRECTION`), so an answer an inbox let through is never refused
    here for a code point the two versions see differently."""
    return (
        isinstance(value, str)
        and 1 <= len(value) <= LIMITS["text"]
        and all(
            c in IN_BODY or (c not in DIRECTION and unicodedata.category(c) not in NEVER)
            for c in value
        )
    )


def checked(item: Mapping) -> dict:
    """The item as it is sent: checked against every limit, without what is only a default.
    ValueError names the first thing the inbox would refuse."""
    if not isinstance(item, Mapping) or set(item) - {"title", *DEFAULTS}:
        raise ValueError(f"an item is a title and any of {sorted(DEFAULTS)}")
    full = DEFAULTS | dict(item)
    options = full["options"]
    if not isinstance(options, list) or len(options) > LIMITS["options"]:
        raise ValueError(f"options: a list of at most {LIMITS['options']}")
    link, expires, hold = full["link"], full["expires"], full["hold"]
    if link is not None and not _text(link, "link", LIMITS["link"]).startswith("https://"):
        raise ValueError("link: https:// only")
    if link is not None and " " in link:
        raise ValueError("link: no spaces")
    if type(full["urgent"]) is not bool:
        raise ValueError("urgent: true or false")
    if type(hold) is not int or not 0 <= hold <= LIMITS["hold_max"]:
        raise ValueError(f"hold: 0 to {LIMITS['hold_max']} seconds")
    if expires is not None:
        try:
            if not (isinstance(expires, str) and EXPIRES_RE.fullmatch(expires)):
                raise ValueError
            datetime.strptime(expires, EXPIRES)
        except ValueError:
            raise ValueError("expires: RFC 3339 in UTC, to the second") from None
    title = _text(full.get("title"), "title", LIMITS["title"])
    if not visible(title):
        raise ValueError("title: something that shows")
    found = {
        "title": title,
        "body": _text(full["body"], "body", LIMITS["body"], lines=True, least=0),
        "link": link,
        "options": [_option(o) for o in options],
        "urgent": full["urgent"],
        "expires": expires,
        "hold": hold,
    }
    if len({o["id"] for o in found["options"]}) != len(found["options"]):
        raise ValueError("options: each id once")
    if sum("text" in o for o in found["options"]) > 1:
        raise ValueError("options: text on one at most")
    return {k: v for k, v in found.items() if k == "title" or v != DEFAULTS[k]}


def canonical(item: Mapping) -> str:
    """One spelling of an item's content: equal for equal content, whatever the order of its
    fields and whether its defaults are written out."""
    return json.dumps(checked(item), sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def ident(prefix: str, item: Mapping) -> str:
    """An id made from the content: other content, other id. The prefix says what kind of
    thing it is, for whoever reads a log."""
    name = f"{prefix}.{hashlib.sha256(canonical(item).encode()).hexdigest()[:16]}"
    if not ID_RE.fullmatch(name):
        raise ValueError("an id is 1 to 120 of A-Z a-z 0-9 . _ : -, the first a letter or digit")
    return name


def sync(wanted: Iterable[str], showing: Iterable[str]) -> tuple[list[str], list[str]]:
    """What to put and what to withdraw, so that what shows is what is wanted. A wanted id
    that is closed is put again each run, and nothing comes of it: its state is the answer."""
    wanted, showing = list(wanted), list(showing)
    have, want = set(showing), set(wanted)
    return [n for n in wanted if n not in have], [n for n in showing if n not in want]


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args):
        return None  # a token goes nowhere else


def _state(found: Mapping) -> str:
    state = found.get("state")
    if not isinstance(state, str) or state not in STATES:
        raise Unwell("the answer names no state")
    return state


class Inbox:
    def __init__(self, url: str, token: str, timeout: float = 20.0) -> None:
        """`token` may end in a line end, as a token read from a file does."""
        if not url.startswith("https://"):
            raise ValueError("the inbox is asked over HTTPS alone")
        if not isinstance(token, str) or not TOKEN_RE.fullmatch(token.strip()):
            raise ValueError("a token is printable ASCII with no spaces")
        self.url, self.token, self.timeout = url.rstrip("/") + "/v1", token.strip(), timeout
        self.open = urllib.request.build_opener(_Stay, urllib.request.ProxyHandler({})).open

    def _call(self, method: str, *path: str, body: dict | None = None, wait: int = 0) -> dict:
        query = f"?wait={wait}" if wait else ""
        url = "/".join([self.url, *(urllib.parse.quote(p, safe="") for p in path)]) + query
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        request = urllib.request.Request(url, data, headers, method=method)
        try:
            with self.open(request, timeout=self.timeout + wait) as answer:
                found = json.loads(answer.read(RESPONSE_BYTES))
        except urllib.error.HTTPError as no:
            try:
                said = json.loads(no.read(10_000))
                why, state = str(said.get("error")), said.get("state")
            except (OSError, ValueError, AttributeError, RecursionError, http.client.HTTPException):
                why, state = "no reason given", None
            if no.code in AGAIN or no.code >= 500:
                raise Unwell(f"status {no.code}: {why}") from None
            raise Refused(no.code, why, state if isinstance(state, str) else None) from None
        except (OSError, ValueError, RecursionError, http.client.HTTPException) as error:
            raise Unwell(type(error).__name__) from None
        if not isinstance(found, dict):
            raise Unwell("the answer is not an object")
        return found

    def put(self, name: str, item: Mapping) -> str:
        """This needs the owner. The item's state: `open` when it is new, and whatever it has
        come to when it is not. Refused 409: other content was put under this id before."""
        if not isinstance(name, str) or not ID_RE.fullmatch(name):
            raise ValueError(
                "an id is 1 to 120 of A-Z a-z 0-9 . _ : -, the first a letter or digit"
            )
        sent = checked(item)
        if "expires" in sent:
            when = datetime.strptime(sent["expires"], EXPIRES).replace(tzinfo=UTC)
            if when > datetime.now(UTC) + timedelta(days=LIMITS["expires_days"]):
                raise ValueError(f"expires: at most {LIMITS['expires_days']} days ahead")
        return _state(self._call("PUT", "items", name, body=sent))

    def items(self) -> dict[str, str]:
        """This agent's items that are not closed: {id: "open" or "answered"}, oldest first."""
        found = self._call("GET", "items").get("items")
        whole = isinstance(found, list) and all(
            isinstance(i, dict)
            and isinstance(i.get("id"), str)
            and isinstance(i.get("state"), str)
            and i["state"] in STATES
            for i in found
        )
        if not whole:
            raise Unwell("the items are not a list of items")
        return {i["id"]: i["state"] for i in found}

    def withdraw(self, name: str) -> str | None:
        """It no longer needs the owner. The item's state after, or None: the inbox never had
        it."""
        try:
            return _state(self._call("DELETE", "items", name))
        except Refused as no:
            if no.status == 404:
                return None
            raise

    def answers(self, wait: int = 0) -> list[dict]:
        """What the owner chose and this agent has not taken, oldest first: {id, option, at}, and
        `text`, the owner's words, when the option chosen carries a text box. Each comes again
        until it is taken, so act by its id: acted on already, it is only taken."""
        held = min(max(wait, 0), LIMITS["wait_max"])
        found = self._call("GET", "answers", wait=held).get("answers")
        whole = isinstance(found, list) and all(
            isinstance(a, dict)
            and all(isinstance(a.get(k), str) for k in ("id", "option", "at"))
            and ("text" not in a or _words(a["text"]))
            for a in found
        )
        if not whole:
            raise Unwell("the answers are not a list of answers")
        return found

    def took(self, name: str, result: str | None = None) -> None:
        """Taken, with one line of what was done with it. One the inbox no longer holds as
        answered (withdrawn since, or never had) is let go."""
        said = plain(result, LIMITS["result"]) if result else ""
        try:
            self._call("POST", "answers", name, body={"result": said} if said else {})
        except Refused as no:
            if no.status not in (404, 409):
                raise
