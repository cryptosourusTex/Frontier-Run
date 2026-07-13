# Portfolio Run Contract v1

A scarce-model window spanning several projects has one run directory:

```text
<run>/
  portfolio-run.json
  log.jsonl
```

`portfolio-run.json` is the only current run manifest. It pins the Frontier Run
governance commit and lists validated project rooms in unique priority order.
Each project entry points to an exact room path and active sprint ID.

Open human blocks remain authoritative in each project's `auth-queue.json`. The
portfolio manifest carries only `{room_id, item_id}` references in `block_refs`,
so there is no second copy to become stale. Historical traversal events belong
in the portfolio `log.jsonl`.

Commands:

```bash
python -m frontier_run init-run <run-dir> --run-id <id>
python -m frontier_run add-room <run-dir> --room <project>/room --priority <n>
python -m frontier_run validate-run <run-dir>
```

The validator rejects mutable governance refs, duplicate priorities, duplicate
rooms, missing active sprints, governance mismatches, invalid rooms, and block
references that do not resolve to an open room item.

## Optional intra-project sprint dependencies

A project entry may opt in to a room-scoped sprint dependency graph:

```json
{
  "room_id": "example-project",
  "room_path": "/projects/example/room",
  "sprint_id": "build",
  "priority": 1,
  "status": "active",
  "sprints": [
    {"sprint_id": "architecture", "depends_on": []},
    {"sprint_id": "build", "depends_on": ["architecture"]}
  ]
}
```

`sprints` is additive and optional; a project without it validates and routes
exactly as before. When present, the validator additionally requires: unique
sprint IDs; unique, non-self dependency edges that resolve only within the
same project's graph; an acyclic, non-empty graph; and that `sprint_id`
always names a current graph member. A dependency is satisfied only by a
sealed `RESULT.json` (`status: DONE`, every `verification[]` entry `passed`,
and a passing, digest-valid `frontier-run close validation` record) —
`PARTIAL`, missing, red, or tampered evidence never satisfies an edge. While
`state.status` is `READY` for a graph-enabled project, `state.active_sprint`
may be `null` and `sprint_id` names the next dependency-ready planned node;
while `ACTIVE` or `CLOSED`, the two must still match, exactly as for a
legacy (non-graph) project.

`frontier-run run-cohort` walks this graph automatically; see the README's
"Autonomous cohort orchestration" section.
