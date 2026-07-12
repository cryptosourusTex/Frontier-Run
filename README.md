# Frontier Run

Frontier Run is a model-availability sprint operating system. It turns a short
window with a frontier model into a governed, resumable run across one or more
projects, while leaving routine continuation work to cheaper workers.

The repository is designed to be pointed at directly:

1. The model reads `START_HERE.md` once.
2. It reads the target project's generated `room/` directory.
3. It works only in the isolated workspace declared by the active sprint.
4. It closes the sprint by producing a machine-valid `RESULT.json`.

Frontier Run is the successor to the useful operating lessons in Fable Ops. It
fixes four structural weaknesses:

- one canonical room schema, referenced consistently by every protocol;
- an immutable governance commit pinned into every room and result;
- worktree or sandbox isolation for every code-changing sprint;
- executable validation of room setup and sprint close-out.

## Quick start

From a committed clone of this repository:

```bash
python -m frontier_run init-room /path/to/project \
  --project-name Example \
  --repository https://github.com/owner/example \
  --project-ref 0123456789abcdef0123456789abcdef01234567 \
  --canonical-path /path/to/project

python -m frontier_run init-sprint /path/to/project/room \
  --sprint-id 2026-07-frontier-1 \
  --objective "Reduce the parser without changing accepted inputs" \
  --success-criterion "All parser tests pass and source bytes decrease" \
  --isolation-mode git_worktree \
  --work-path /path/to/worktrees/example-frontier-1 \
  --branch frontier/2026-07-parser

python -m frontier_run validate /path/to/project/room
```

To hand an improvable-code run to Vineyard, first bind the envelope with
Vineyard, then seal it into the active sprint:

```bash
python -m vineyard bind-frontier run.json --room /path/to/project/room
python -m frontier_run attach-output /path/to/project/room run.json \
  --kind vineyard-run
# Fill the remaining RESULT.json close-out fields and set DONE or PARTIAL.
python -m vineyard validate-frontier \
  /path/to/project/room/sprints/2026-07-frontier-1/OUTPUTS/run.json \
  --room /path/to/project/room
```

The copied artifact and its SHA-256 digest become part of `RESULT.json`; the
original working file is no longer the authoritative handoff.

For a multi-project window, create a portfolio run and attach validated rooms:

```bash
python -m frontier_run init-run /path/to/frontier-runs/2026-08 \
  --run-id 2026-08-frontier
python -m frontier_run add-room /path/to/frontier-runs/2026-08 \
  --room /path/to/project/room --priority 1
python -m frontier_run validate-run /path/to/frontier-runs/2026-08
```

At close-out, fill `room/sprints/<id>/RESULT.json`, then run:

```bash
python -m frontier_run validate /path/to/project/room --close
```

The validator uses only the Python standard library. See `ROOM_CONTRACT.md` for
the project contract and `PORTFOLIO_RUN.md` for multi-project traversal.

## Portable program packets

The `programs/` directory may contain versioned planning and verification
packets for multi-project work. These packets are non-authoritative inputs; they
are not live Frontier Run rooms and must not be passed to
`python -m frontier_run validate` as though they were.

Create canonical rooms with `python -m frontier_run init-room`, create an
external portfolio with `python -m frontier_run init-run`, and keep their mutable
state and host-bound absolute paths outside this governance repository. A
portable packet may add a stricter, project-specific release gate, but it never
replaces the native room validator.

## Scope

Frontier Run can manage any project regime. It does not define the project's
correctness oracle. For improvable-code projects, point the sprint at Vineyard;
Vineyard then coordinates CPCs, Cellar verification, optimization engines, and
promotion evidence.
