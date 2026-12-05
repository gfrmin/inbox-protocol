# CLAUDE.md

The inbox protocol and its client. README.md says what this is; PROTOCOL.md is the interface.
This repo is public: it names no machine, agent, person or credential of anyone's, and its
examples use `example` hosts.

- Default branch is `master`. It moves only by pull request, and `tests` must pass.
- **Standard library only**, Python 3.12 or later. An agent may take the one file with no
  package manager.
- **PROTOCOL.md first.** A change to the protocol is made there, then in the client, in the same
  pull request; the limits block in PROTOCOL.md and `LIMITS` in the client are held equal by a
  test. Raise `version` in `pyproject.toml` and `VERSION` in the client together, and tag
  `v<version>` after the merge. A tag, once pushed, never moves.
- **Fail closed.** An answer from the inbox that is not what the protocol says is `Unwell`,
  never believed.
- When you plant a fault to prove a test bites, run pytest with `PYTHONDONTWRITEBYTECODE=1` and
  `-p no:cacheprovider`.
- Run before pushing: `uvx ruff@0.17.5 check .`, `uvx ruff@0.17.5 format --check .`, and
  `uv run --isolated --no-editable --with pytest pytest tests -q`.
- CI also checks, over every code point, that what the client accepts on one Unicode version an
  inbox accepts on another (`tools/categories.py`, `tools/agree.py`). When a new Python comes
  out, add it there.
- Worktrees go under `~/git/worktrees/inbox-protocol/<name>`.
