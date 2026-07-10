# Room Contract v1

Every project has exactly one persistent `room/` directory:

```text
room/
  room.json
  state.json
  auth-queue.json
  log.jsonl
  sprints/
    <sprint-id>/
      sprint.json
      MISSION.md
      CONSTRAINTS.md
      OUTPUT_CONTRACT.md
      RESULT.json
      TOKENS.csv
      INPUTS/
      OUTPUTS/
```

There are no numbered aliases and no alternate historical filename scheme.

## Authority

- `room.json`: immutable room identity, project base, governance pin, regime,
  and reserved human actions.
- `state.json`: the only current-state snapshot.
- `auth-queue.json`: the only current list of open human blocks.
- `log.jsonl`: append-only history; never interpreted as current state.
- `sprint.json`: immutable framing and isolation contract for one sprint.
- `RESULT.json`: authoritative sprint outcome.
- `OUTPUTS/`: portable, content-addressed artifacts named by `RESULT.json`.

JSON Schemas live in `schemas/`. The Python validator applies additional
cross-file and filesystem rules that JSON Schema alone cannot express.

Multi-project ordering is kept outside project rooms in `portfolio-run.json`.
See `PORTFOLIO_RUN.md`.
