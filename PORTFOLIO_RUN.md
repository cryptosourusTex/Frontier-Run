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
