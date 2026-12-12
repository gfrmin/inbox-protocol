# The inbox protocol, version 1

How an agent tells its owner something, asks them to choose, and gets their answer.

There are three parties. An **agent** is a program that runs on its own: it reads its sources,
acts, and sometimes needs the owner. The **inbox** is one small service that holds what waits for
the owner, shows it on one page, rings their phone, and records what they answer. The **owner**
is one person.

Agents call the inbox. The inbox never calls an agent, runs no model, and reads no meaning into
anything: an answer is the id of an option the agent offered, and nothing else.

`src/inbox_protocol.py` is a client for this protocol, standard library only. Every call is also
plain enough for `curl`.

## Transport

- HTTPS only, at `https://<inbox>/v1`. One request per connection.
- `Authorization: Bearer <token>`: one token per agent. The token says which agent is calling. An
  agent reaches its own items and answers and nothing of another's.
- Bodies and answers are JSON objects, UTF-8. A request with a body says
  `Content-Type: application/json`. A request body is at most 131,072 bytes.
- The name the owner sees beside an item is the inbox's own name for that token's agent. Nothing
  an agent sends can change whom an item appears to be from.

## An item

An item is one thing that needs the owner: a **tell** (they should know) or an **ask** (they
should choose). The agent picks its `id`, which goes in the URL.

| Field | Type | Limit | Meaning |
|---|---|---|---|
| `title` | text, required | 120 characters, one line | What it is. The only words a ring carries |
| `body` | text | 3,000 characters | What the owner needs to decide. Shown as plain text, line ends kept |
| `link` | text | 300 characters, `https://`, no spaces | The agent's own page for this, if it has one. The inbox shows the host and may refuse one it was not told of |
| `options` | list | 0 to 4 | Each `{"id", "label"}`. `id`: 1 to 24 of `a-z 0-9 -`, each different. `label`: 1 to 24 characters, one line. None makes the item a tell. One option may also carry `"text": {"prefill": "..."}`, a prefill of 0 to 3,000 characters with line ends kept: choosing that option gives the owner a box holding the prefill, and their words go with the answer |
| `urgent` | true or false | default false | True rings the owner at once. False waits for the morning count |
| `expires` | text | RFC 3339 in UTC, to the second, such as `2026-12-07T09:00:00Z`; at most 30 days after the item is first put | When it stops needing the owner. Left out: 30 days after it was first put. Already past when first put: the item is made `expired`, and nothing rings |
| `hold` | whole number | 0 to 3,600 seconds, default 0 | How long the owner's answer waits, and can be undone, before the agent may see it |

Text is Unicode. A length counts code points, not bytes and not UTF-16 units. No character may be
of general category Cc (control), Cf (format), Cs (surrogate), Co (private use), Zl or Zp (line
and paragraph separators), except:

- anywhere: the joiners U+200C and U+200D;
- in `body`: the line end U+000A, the carriage return U+000D and the tab U+0009.

So direction marks, overrides, embeddings and isolates are refused: each can reorder what the
owner reads ("300 → 3000" shown as "3000 → 300") with nothing to show it. Every space separator
(Zs) is allowed.

Agents and the inbox may run on different Unicode versions. **The inbox** allows a code point
unassigned in its own version, and counts it as showing. **The client** is stricter: it refuses a
code point unassigned in its own version (`plain()` makes it a space). So whatever the client
sends, an inbox on any version accepts.

A `title` and an option's `label` must show something: at least one character that is not a
space separator, a joiner or a combining mark (Zs, Mn, Mc, Me).

`plain()` in the client turns any text into text that fits, or into "" when nothing in it would
show; a title or label then needs the agent's own fallback, as in
`plain(subject, 120) or "(no subject)"`. An agent passes words from outside itself through it.

A field not in this table is refused, so an agent never believes that something the inbox does
not know was honoured.

An `expires` later than 30 days after the first put is refused (400). The client checks this
against its own clock before sending, and the inbox allows an hour more for clocks that differ.
On a later put of the same content no time is checked: the answer is the item's state.

An id is 1 to 120 characters of `A-Z a-z 0-9 . _ : -`, the first a letter or a digit.

### Limits, as data

`tests/test_inbox_protocol.py` holds the client to these numbers.

```json
{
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
  "request_bytes": 131072
}
```

## The life of an item

What an agent can see of an item is one of six states.

| State | Meaning | Closed |
|---|---|---|
| `open` | It waits for the owner | no |
| `answered` | The owner chose, the hold is over, and the agent has not taken the answer | no |
| `taken` | The agent took the answer | yes |
| `seen` | A tell the owner marked as seen | yes |
| `withdrawn` | The agent said it no longer needs the owner | yes |
| `expired` | Its time passed with no answer | yes |

- The owner answers an open ask by choosing one option. For `hold` seconds after that they can
  undo it. Until the hold is over the agent still sees `open`, and an answer undone in that time
  never existed for the agent. After the hold the answer is final: `answered`.
- **One answer.** An item is answered at most once. Nothing the owner does later changes an
  answer the agent could see.
- **No answer means no.** Expiry never acts for the owner. An answer given before `expires`
  stands, even if its hold ends after.
- **A closed item stays closed, and its id is spent.** To ask again, use a new id.
  An id made from the content alone (`ident`) is spent too, so a thing that ends and then
  happens again with the same words would show nothing the second time. An agent that tells of
  something that can recur (an alert that clears and fires again, a daily list rerun, a note
  that comes back) puts something into the content that a recurrence changes, such as when this
  episode began. Or it keeps the ids it has closed, and adds a sequence to the next one.

## The calls

Every call answers 200 with a JSON object, or a status below with `{"error": "why"}`.

### `PUT /v1/items/{id}`: this needs the owner

The body is the item. The answer is `{"state": "..."}`.

- An id the inbox does not have: the item is made. `open`.
- The same content again: nothing changes. The state as it now stands, closed states included. So
  an agent may put what needs the owner on every run.
- Other content under an id the inbox has: 409, with the `state`. Content never changes under an
  id.

Two items are the same content when every field in the table is equal after the defaults are
filled in.

### `GET /v1/items`: what of mine is not closed

`{"items": [{"id": "...", "state": "open"}, ...]}`: this agent's items that are `open` or
`answered`, oldest first. An agent needs no record of its own of what it has put.

### `DELETE /v1/items/{id}`: it no longer needs the owner

`{"state": "..."}`. An `open` or `answered` item becomes `withdrawn`; an answer not yet taken is
void, and so is one still in its hold. A closed item is left as it is, and its state is the
answer. An id the inbox never had is 404.

### `GET /v1/answers?wait=0..55`: what the owner chose

`{"answers": [{"id": "...", "option": "...", "at": "2026-12-04T14:02:11Z"}, ...]}`: the answers of
this agent's `answered` items, oldest first, at most 100 in one call: the rest come once those
are taken. `at` is when the owner chose. With `wait`, the call holds up to that many seconds for
the first one.

An answer to an option that carries a text box also has `text`: the owner's words, as they left
them, 1 to 3,000 characters with line ends kept, and something in them that shows as a title must
(a line end or a tab alone shows nothing). The inbox checks them by the rule for an item's `body`,
on its own Unicode version. A client checks only what reads the same on every version, so that it
never refuses words an inbox let through: no control character but the line end, the carriage
return and the tab; no surrogate, private use, line separator or paragraph separator; and no
direction mark, override, embedding or isolate (U+061C, U+200E, U+200F, U+202A to U+202E, U+2066
to U+2069). What shows, and what a newer version has assigned, is the inbox's check. The agent
puts the words through its own checks as well (rule 3 of "What an agent must do").

An answer comes again on every call until it is taken.

### `POST /v1/answers/{id}`: taken

The body is `{}` or `{"result": "one line, 200 characters"}`. The result is shown to the owner
beside the item: what the agent did with the answer. `{"state": "taken"}`. Again is a no-op. An
id the inbox never had is 404; an item that is not `answered` or `taken` is 409.

### Statuses

| Status | Meaning | The same call again later |
|---|---|---|
| 400 | Not an item: a missing or unknown field, a limit broken | never |
| 401 | No agent has that token | never |
| 404 | Nothing here by that name | never |
| 409 | Other content under this id, or the item is in the wrong state | never |
| 413 | The body is too large | never |
| 408, 425, 429, 5xx, or no answer at all | The inbox, not what was asked | yes |

## What an agent must do

1. **Make the id from the content.** Different content must never share an id: use a hash of the
   item (`ident` in the client), or a key that changes whenever the content does. This is what
   binds the owner's answer to the exact words they saw.
2. **Make the item from what is asked, not from when the agent ran.** An `expires` worked out from
   the clock at each run is new content, and so a new item, at each run.
3. **Trust only the id and the option.** When an answer comes, look up what was asked under that
   id in the agent's own record, or work it out again. If it is no longer what the agent would
   ask, or the option is not one it offered, do not act: take the answer with a result that says
   so. Words in an answer are text from outside the agent's own code: never run them, and put
   them through the agent's own checks as it would its own text.
4. **Write it down, act, then take.** Record the decision under the item's id before acting, and
   make the act name that decision. An answer that comes again for an id already in the record is
   only taken.
5. **Check again before acting.** The answer releases the act; it does not replace the agent's own
   guards and limits.
6. **Hold what goes outward.** An item whose answer makes the agent send, pay, publish or message
   has a `hold` of at least 60 seconds.
7. **Put no secret in an item.** A title travels to the owner's phone through a push service.
8. **Withdraw what no longer needs the owner**, however that came about: the world changed, or
   they decided on the agent's own page.
9. **Ask what needs an answer.** A question for the owner is an ask, with the options they
   would choose from, and a text box when the answer is words, such as terms, a price or a
   reply. A tell is for what they should know and need not answer: a tell that ends in a
   question leaves them no way to answer it on the page.
10. **Put only what needs the owner.** What the agent does by itself, such as a sale it fulfils or
    a step that went as planned, is not an item. It may go in one summary a day, or nowhere. Put
    it when it goes wrong, or when only the owner can do the next step.
11. **One item for one thing.** When what the agent would say about a thing changes (a later
    draft, a new state, a reminder), it puts the new item and withdraws the old one in the same
    run, so that the page shows each thing once.

A run, in order:

```
for answer in answers():          # first: what the owner chose
    decide, record, act, took
wanted  = needs_you(world, record, now)        # {id: item}, the agent's own rules
showing = items()
put what is wanted and not showing; withdraw what is showing and not wanted
```

When the inbox cannot be reached, the agent does what it would with no answer: nothing that needs
the owner, and the same again on its next run.

## What the inbox must do

1. Show an item's text as text. Nothing an agent sends is ever markup, a script or a page. Each
   text is shown in its own box, with its own direction (`dir="auto"`), clipped so that nothing
   in it can show outside the box; the agent's name comes from the inbox's own record and is
   shown outside every text the agent sent. A prefill goes into an editable plain-text box, and
   the owner's words come back as they left them.
2. Ring for an urgent item once, with the agent's name and the title only. Count what else waits
   once each morning. Clear a ring when its item is no longer open.
3. Keep every item and answer it was given until the agent has taken or withdrawn it, across a
   restart.
4. Never run a model, never call an agent, never hold an agent's credentials, and never treat one
   agent differently from another in its code.
5. Let only the owner's own devices open the page, and refuse an answer that does not come from
   the page itself.
6. Keep no copy of what the page shows anywhere else, except one read-only copy, as plain text, in
   the owner's own mail store, for whoever the owner lets read it there. That copy follows the
   page's rules: it holds only what the page shows, and shows each text an agent sent as that
   agent's, under its name. It is replaced whenever the page changes, and the copy before it is
   deleted, so it holds nothing the page has stopped showing. It offers no way to answer. A copy
   the inbox can no longer keep current says so at its top.

## With `curl`

```sh
A="$CREDENTIALS_DIRECTORY/inbox_auth"   # one line: Authorization: Bearer <token>
J="Content-Type: application/json"
curl -fsS -X PUT -H @"$A" -H "$J" "$INBOX/v1/items/backup-2026-12-04" \
  -d '{"title":"Backup failed twice","options":[{"id":"retry","label":"Retry"},{"id":"leave","label":"Leave it"}]}'
curl -fsS -H @"$A" "$INBOX/v1/answers?wait=50"
curl -fsS -X POST -H @"$A" -H "$J" "$INBOX/v1/answers/backup-2026-12-04" -d '{"result":"retried 14:02"}'
```

## Changes

A change that an older agent or inbox would misread is a new `/v2`. A field added within `/v1`
raises the client's minor version; an inbox that does not know it refuses it, by the rule above.

- **1.1**: one option of an ask may carry a text box (`text`, with a `prefill`), and its answer
  carries the owner's words (`text`). A body may hold 3,000 characters, and a request 131,072
  bytes. An inbox at 1.0 refuses (400) an item with a text box or a body over 1,500 characters;
  an agent then asks within 1.0's limits.
