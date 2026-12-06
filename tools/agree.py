"""Whatever the client accepts on one Unicode version, an inbox that follows PROTOCOL.md accepts
on the other, in both directions, as a title and as a body. And the owner's words that an inbox
lets through on one version, the client takes on the other. Exit 1 names what would be refused.

    python3 tools/agree.py a.json b.json    # each written by tools/categories.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import inbox_protocol as client


def accepts(refused: frozenset, categories: list, i: int, lines: bool) -> bool:
    c = chr(i)
    fits = c in client.ALLOWED or (lines and c in client.IN_BODY) or categories[i] not in refused
    shows = c not in client.ALLOWED and categories[i] not in client.UNSEEN
    return fits and (lines or shows)


def words(categories: list, i: int) -> bool:
    """The client's check of an answer's words (`_words`), one code point, on these categories."""
    c = chr(i)
    return c in client.IN_BODY or (c not in client.DIRECTION and categories[i] not in client.NEVER)


def main(a: str, b: str) -> int:
    sides = [json.loads(Path(f).read_text()) for f in (a, b)]
    wrong = 0
    for mine, theirs in (sides, sides[::-1]):
        for lines in (False, True):
            refused = [
                hex(i)
                for i in range(0x110000)
                if accepts(client.STRICT, mine["categories"], i, lines)
                and not accepts(client.REFUSED, theirs["categories"], i, lines)
            ]
            where = "body" if lines else "title"
            print(f"client {mine['version']} -> inbox {theirs['version']}, {where}: {len(refused)}")
            if refused:
                print("  refused:", " ".join(refused[:20]))
            wrong += len(refused)
        # the owner's words: let through by an inbox on `theirs`, taken by the client on `mine`
        dropped = [
            hex(i)
            for i in range(0x110000)
            if accepts(client.REFUSED, theirs["categories"], i, True)
            and not words(mine["categories"], i)
        ]
        print(f"inbox {theirs['version']} -> client {mine['version']}, words: {len(dropped)}")
        if dropped:
            print("  dropped:", " ".join(dropped[:20]))
        wrong += len(dropped)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
