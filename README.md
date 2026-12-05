# inbox-protocol

Programs that run on their own (agents) sometimes need their owner: to know something, or to
choose. This is how such an agent asks one small service, the inbox, to put the question in front
of its owner, and how it gets the answer back.

- [`PROTOCOL.md`](PROTOCOL.md): the protocol, version 1. Five calls over HTTPS with a bearer
  token, an item of seven fields, six states, and what an agent and an inbox must each do.
- [`src/inbox_protocol.py`](src/inbox_protocol.py): a client for it in one file, standard library
  only, Python 3.12 or later.

The inbox runs no model and reads no meaning into anything. The owner's answer is the id of an
option the agent offered; the agent checks it against its own record and acts behind its own
guards. An answer can wait out a hold, in which the owner can undo it, before the agent sees it.

## Use it

With uv, pinned to a tag:

```toml
[project]
dependencies = ["inbox-protocol"]

[tool.uv.sources]
inbox-protocol = { git = "https://github.com/gfrmin/inbox-protocol.git", tag = "v1.0.0" }
```

Or take the one file, checked against its hash, where there is no package manager:

```sh
curl -fsSLo inbox_protocol.py https://raw.githubusercontent.com/gfrmin/inbox-protocol/v1.0.0/src/inbox_protocol.py
sha256sum inbox_protocol.py   # compare with the hash you pinned
```

A run of an agent:

```python
from inbox_protocol import Inbox, Unwell, ident, sync

inbox = Inbox("https://inbox.example:6170", token)
for answer in inbox.answers(wait=50):  # first: what the owner chose
    ...  # check it against the record, record it, act
    inbox.took(answer["id"], "sent 14:02")
wanted = {ident("draft", item): item for item in needs_you(world, record, now)}
# needs_you builds each item's text with plain(text, LIMITS["title"]) and the like, so that
# words from outside (a listing, a mail) never make an item the inbox would refuse
put, gone = sync(wanted, inbox.items())
for name in put:
    inbox.put(name, wanted[name])
for name in gone:
    inbox.withdraw(name)
```

`Unwell` means try again later; `Refused` means never, and says why; a `ValueError` is an item the
inbox would refuse, raised before anything is sent. Shell agents can use `curl` (see the end of
`PROTOCOL.md`).

## Changing it

The protocol changes first, then the client, in one pull request with a raised `version` in
`pyproject.toml` and `VERSION` in the client (a test holds them equal), and a new tag after the
merge. A change that an older agent or inbox would misread is a new `/v2`. Run before pushing:

```sh
uvx ruff@0.17.5 check . && uvx ruff@0.17.5 format --check .
uv run --isolated --no-editable --with pytest pytest tests -q
```

MIT licensed.
