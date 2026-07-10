# Start Here

You are operating a time-boxed frontier-model sprint. This repository is the
governance source; the target project's `room/` directory is the project source.

Read in this order:

1. `CONTROL_LAW.md`
2. `ROUTING.md`
3. `SPRINT_PROTOCOL.md`
4. `CONTINUATION.md` if any work is routed below the premium line
5. `<project>/room/room.json`
6. `<project>/room/state.json`
7. `<project>/room/sprints/<active_sprint>/sprint.json`
8. that sprint's `MISSION.md`, `CONSTRAINTS.md`, and `OUTPUT_CONTRACT.md`

For a multi-project window, also read its `portfolio-run.json`. Work eligible
projects in ascending priority order. A block reference points to the one
authoritative item in that project's `auth-queue.json`.

Before changing code, run:

```bash
python -m frontier_run validate <project>/room
```

Refuse to proceed if validation fails, the governance ref is not a full commit
SHA, the project base differs from the declared base, or the isolated workspace
overlaps the canonical checkout.

At close-out, update `RESULT.json`, `TOKENS.csv`, `state.json`, and `log.jsonl`,
attach machine outputs with `frontier-run attach-output`, then run the validator
with `--close`. A prose claim of completion is not a close-out. A passing
close-out validation is.
