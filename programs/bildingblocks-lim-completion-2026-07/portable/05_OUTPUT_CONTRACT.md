# 05 — OUTPUT CONTRACT

## Frontier outputs

1. `frontier/LIM_GATE_CONTRACT.md` — exhaustive text-surface, evidence,
   non-vacuity, malformed-input, and pair semantics.
2. `frontier/LIM_TRAINING_EVAL_CONTRACT.md` — T0, corpus, evaluation, training,
   corrections, provenance, compute, and recommendation semantics.
3. `frontier/BILDINGBLOCKS_RUNTIME_CONTRACT.md` — graph identity, schema
   validation, solve lifecycle, statuses, units, and solver/UI result contract.
4. `frontier/BILDINGBLOCKS_COMPONENT_SCOPE.md` — human-owned surface and component
   inventory decision form.
5. `frontier/GENERATED_CODE_SECURITY_CONTRACT.md` — iLogic trust, escaping,
   review, and execution boundaries.
6. `frontier/ADVISORY_BRIDGE_CONTRACT.md` — digest-bound, replay-safe,
   side-effect-free advisory integration separate from human application.
7. `frontier/FRONTIER_DECISION_RECORD.md` — frozen decisions, rejected
   alternatives, human-reserved items, and known limitations.
8. `frontier/ACCEPTANCE_MATRIX.json` plus `frontier/ORACLE_LOCK.json` — one
   five-phase gate per package and content-addressed normative artifacts.

## Execution outputs

9. One isolated source-repository candidate per ready package.
10. Worker and checker receipts tied to exact repositories, base/candidate SHAs,
    Git-derived diffs, frozen hashes, retained logs, and trusted attestations.
11. Append-only transition evidence; package state is never taken from an editable
    status field.
12. A technical release recommendation before a separately authorized publication.

## Runnable check-of-the-check

```bash
python3 scripts/verify_program.py lint
python3 scripts/verify_program.py selfcheck
python3 scripts/verify_program.py frontier-status
python3 scripts/verify_program.py ready <package-id>
python3 scripts/verify_program.py receipt <receipt.json>
```

The linter rejects missing room files, package dependency cycles, dangling IDs,
worker/checker identity collisions, missing acceptance commands, critical work
without an independent frontier checker, and lower-tier work with no frontier
design-lock ancestor.

## Definition of done

All blocker/high packages required by the accepted v0.1 boundary are independently
verified; remaining lower-risk work is closed or explicitly human-deferred; both
source branches are green; the bridge remains advisory-only; the room is resumable;
and no merge, release, deploy, visibility change, generated-code execution, or
training spend occurred without authorization.

## Partial-but-clean stopping point

The room may stop as a provisional fail-closed scaffold while source access is
blocked. Preview packets are not green execution packets. It may not claim worker
release or project completion until every readiness and target receipt gate passes.
