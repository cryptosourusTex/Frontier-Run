# Run-Cohort Architecture

Status: proposed architecture; not accepted for build.

This package designs the autonomous `run-cohort` loop without changing production
behavior. It extends the existing portfolio manifest, room state, result outputs,
authorization queue, and append-only log. It does not introduce an `epic.json` or
another current-state store.

## 1. Decisions fixed by this package

1. `run-cohort` is a Frontier-Run CLI subcommand. Arthur calls it; Arthur does not
   own a second evaluator.
2. The decision core is a pure function over a normalized immutable input. File
   reads, Git inspection, model calls, validation, and mutation are outside it.
3. A project entry may opt into an intra-project sprint DAG through an optional
   `sprints` array. Each node explicitly names `depends_on`; absence of `sprints`
   preserves the v1 single-sprint behavior.
4. A distinct judge returns one of `allow`, `block`, `revise`, or `escalate` in a
   content-addressed `judge_verdict` artifact.
5. `allow` is necessary but not sufficient for close. The declared exact verifier
   must also have a recorded, digest-bound green result for the judged commit.
6. Reserved actions dominate every other decision. The loop seals results but
   never accepts, merges, deploys, enables, or publishes them.
7. `CLOSED` is a real one-tick lifecycle state. A green close moves `ACTIVE` to
   `CLOSED`; a later tick advances the epic and returns the room to `READY`.

## 2. Component boundary

```text
portfolio-run.json + room files + isolated Git evidence
                        |
                        v
            NormalizedInputAssembler   (impure, read-only)
                        |
                        v
             decide_room(input)         (pure, deterministic)
                        |
                        v
          PlanningEnvelope(Decision, same input snapshot)
                        |
                        v
              CohortExecutor             (impure, idempotent)
                        |
          +-------------+--------------+
          |             |              |
      agent route   Frontier CLI    auth/log/state writes
```

The assembler may reject malformed or ambiguous evidence. Rejection becomes the
typed `input_error` value in the normalized input and never a guessed state. In particular, it never
parses `state.next_step`, chooses the newest artifact by timestamp, or treats a
dirty worktree as a retained candidate.

The cohort walker sorts projects by the already-unique `priority` value and asks
the pure core for one decision per room. `HALT`, `SKIP_ROOM`, and `UNREACHABLE`
all cause the walker to continue to the next project after the executor records
the required evidence or idempotent block.

## 3. Portfolio sprint dependency extension

The proposed complete schema is
`schemas/portfolio-run-v1-with-sprint-dependencies.schema.json`. The only new
manifest field is optional `projects[].sprints`:

```json
{
  "sprints": [
    {"sprint_id": "architecture", "depends_on": []},
    {"sprint_id": "build", "depends_on": ["architecture"]}
  ]
}
```

The extension is deliberately room-scoped. Sprint IDs may repeat in different
rooms; dependency references may not cross rooms. When `sprints` is present, the
portfolio validator must enforce the graph properties that JSON Schema cannot:

- node IDs are unique within the project;
- every dependency resolves to a node in the same project;
- there are no duplicate edges or self edges;
- the graph is acyclic;
- the existing `project.sprint_id` always names a graph node, including the last
  sealed node after graph completion;
- ties between simultaneously eligible nodes resolve by array order. The immutable
  input snapshot carrying that selected ID travels beside the exact Decision to the
  executor, so the executor never selects or recomputes.

A dependency is satisfied only by a prior `RESULT.json` with `status: DONE`, all
verification records passed, and a `frontier-run close validation` record whose
evidence path names an attached, digest-valid `close-validation-report`. The
assembler checks that report's exact `validate --close` command and zero exit code;
its derived `evidence_valid` boolean is normalized input, not a persisted field.
`PARTIAL`, a missing/tampered report, a red record, or an unavailable gate does not
satisfy an edge. Historical results supply dependency evidence; the portfolio does
not copy their statuses.

If `sprints` is absent, the project is a degenerate one-node epic using the
existing `project.sprint_id`. The legacy fixture proves this remains valid.

### READY transition compatibility

The current portfolio validator requires `project.sprint_id` to equal
`state.active_sprint`, and `add-room` requires an active sprint. The build sprint
must make one narrowly scoped compatibility change for graph-enabled projects:

- while `state.status == READY`, `state.active_sprint` may be null and
  `project.sprint_id` names the next dependency-ready planned node;
- while `ACTIVE` or `CLOSED`, the two sprint IDs must still match;
- a legacy project without `sprints` keeps the existing validation behavior.

This rule permits the required READY tick without creating another cursor or
weakening validation for existing v1 portfolios.

## 4. Normalized input contract

`decide_room` accepts one immutable `RoomDecisionInput` value:

```text
RoomDecisionInput
  room_id: string
  status: READY | ACTIVE | CLOSED
  active_sprint_id: string | null
  reserved_actions: frozenset[string]
  requested_action: string | null
  open_block_ids: tuple[string, ...]
  input_error: null | {kind: string, evidence_refs: tuple[string, ...]}
  epic_cursor:
    state: eligible | complete | deadlocked
    next_sprint_id: string | null

  candidate: null | CandidateSnapshot
    commit: full lowercase SHA
    doer_model_id: non-empty string
    verifier:
      declared_command: non-empty string
      executed_command: non-empty string
      outcome: passed | failed | unavailable
      evidence_ref: OUTPUTS basename or null
      evidence_digest: sha256 digest or null
      evidence_valid: boolean

  judge_verdict: null | JudgeVerdict
    room_id, sprint_id, verdict, judged_commit,
    judge_model_id, evidence_ref, rationale

  continuation: null | ContinuationContract
    frozen_seam: non-empty string
    verifier_command: non-empty string
```

### Authoritative source mapping

- `status` and `active_sprint_id` come only from `state.json`. The core never
  routes from `sprint.json.status`. This is deliberate: Control Law section 3 says
  current truth lives only in `state.json`, the mission explicitly names
  `state.json.status`, and current `init-sprint` leaves immutable framing status
  READY while current room state becomes ACTIVE. The harness exercises that exact
  mismatch and proves the ACTIVE route wins.
- `reserved_actions` comes from `room.json`; `requested_action` is a typed action
  proposed by the executor or caller, never inferred from free text.
- `open_block_ids` are the IDs of open `auth-queue.json` items.
- `input_error` records schema-invalid, unsafe, missing, digest-mismatched, or
  ambiguous candidate/verdict evidence. It dominates lifecycle routing and halts.
- `epic_cursor` is computed from the optional sprint graph and sealed historical
  results. It is `deadlocked` when nodes remain but none is dependency-ready, and
  its selected ID is the first eligible node in declared array order.
- A retained candidate is a committed full SHA in the active
  `RESULT.landing.result_ref`, bound to one content-addressed
  `candidate-provenance` output. Workspace dirtiness is not a candidate.
- A current judge verdict is the unique valid `judge_verdict` output whose room,
  sprint, and `judged_commit` match that candidate. Zero matches means no verdict;
  more than one sets `input_error` and fails closed.
- When state is CLOSED and RESULT status is DONE or PARTIAL with a passed close
  gate, candidate and verdict artifacts are historical evidence: the assembler
  emits `candidate: null` and `judge_verdict: null`. Thus a sealed result advances
  through the reachable CLOSED/no-candidate/no-verdict cell.

The runner writes candidate provenance through the existing generic output
mechanism. Its concrete schema is `schemas/candidate-provenance.schema.json`, its
kind is `candidate-provenance`, its schema version is
`frontier-run/candidate-provenance-v1`, and its media type is
`application/vnd.frontier-run.candidate-provenance+json`:

```json
{
  "schema_version": "frontier-run/candidate-provenance-v1",
  "room_id": "example-project",
  "sprint_id": "build",
  "candidate_commit": "1111111111111111111111111111111111111111",
  "doer_model_id": "frontier-coder-v1",
  "declared_verifier_command": "python -m unittest",
  "executed_verifier_command": "python -m unittest",
  "verifier_outcome": "passed",
  "evidence_ref": {
    "path": "OUTPUTS/verifier-report.json",
    "digest": "sha256:ca9ec444286445a4537a9d701aacefaab8ba0f5124e4716c75601cf6148b2909"
  }
}
```

This artifact reuses `RESULT.outputs`; it is not a new state store. Its purpose is
to make candidate presence, doer identity, and verifier binding resumable rather
than session-local.

For a continuation route, both the active sprint and result must name the same
frozen seam and exact verifier as required by `ROUTING.md`. The build sprint adds
this optional, backward-compatible shape to `sprint.json`:

```json
{
  "continuation": {
    "frozen_seam": "package.module:callable",
    "verifier_command": "python -m unittest tests.test_module"
  }
}
```

For a continuation route, `RESULT.continuation.required` must be true and its
`frozen_seam` and `verifier_command` must equal the two sprint fields exactly. A
v1 sprint without the optional object is valid but cannot be sent below the
premium line.

## 5. Pure output contract

The function returns exactly one object:

```text
Decision
  room_id: string
  decision: ROUTE_ARCHITECT | ROUTE_FRONTIER_CODER | ROUTE_JUDGE |
            ROUTE_CONTINUATION | SEAL_RESULT | HALT | SKIP_ROOM |
            ADVANCE_EPIC | COMPLETE_EPIC | UNREACHABLE
  line: premium | continuation | null
  target_agent: architect | frontier-coder | independent-judge |
                continuation-worker | null
  reason: stable lower_snake_case reason code
  halt_reason: string, present only for HALT or UNREACHABLE
```

No timestamp, random value, filesystem path discovery, mutation request, or model
response appears in the pure function. The cohort walker emits a planning envelope
containing the exact Decision plus the same immutable input snapshot; the executor
consumes `input.epic_cursor.next_sprint_id` only when the Decision is
`ROUTE_ARCHITECT` or `ADVANCE_EPIC`. The Decision shape remains exactly the governed
six fields above. `line` is null for control/executor decisions; tagging a seal or
halt as model work would misstate routing policy.

## 6. Total decision table and precedence

`decision-table.json` is the enumerable source of truth. It contains one row for
each of the 30 values in:

```text
READY | ACTIVE | CLOSED
  x candidate absent | present
  x no verdict | allow | block | revise | escalate
```

Each row resolves to one named rule. Rules with additional normalized inputs have
explicit, mutually exclusive cases; there is no implicit `else`.

Precedence is fixed:

1. A requested reserved action returns `HALT/reserved_action` for every lifecycle
   cell, even if another block or malformed state also exists.
2. An existing open authorization item returns `SKIP_ROOM/open_auth_block`.
3. A non-null `input_error` returns `HALT/normalized_input_error`.
4. Lifecycle reachability resolves from the 30-cell table.
5. A verdict must bind the candidate commit, room, and sprint; its judge model must
   differ from candidate doer provenance. Any mismatch fails closed.
6. `allow` may seal only with an exact-command match, `passed` outcome, present
   evidence, and matching digest. Red evidence applies the revision rule;
   unavailable or invalid evidence halts.
7. A revision uses continuation only when both frozen seam and exact verifier are
   present in sprint and result and the verifier equals candidate provenance.
   Otherwise it returns to the frontier coder on the premium line.
8. READY and CLOSED rules resolve `eligible`, `complete`, and `deadlocked` epic
   cursor values explicitly.

`UNREACHABLE` is fail-closed input corruption, not success. The executor records
the error, creates or reuses a human block, and moves to the next room.

## 7. Routing map

| Decision | Line | Target | Policy justification | Preconditions |
|---|---|---|---|---|
| `ROUTE_ARCHITECT` | premium | architect | Novel framing and coupled constraints | Dependency-ready node |
| `ROUTE_FRONTIER_CODER` (initial) | premium | frontier-coder | Initial candidate construction | ACTIVE, no retained candidate |
| `ROUTE_JUDGE` | premium | independent-judge | Independent adversarial evaluation | Candidate and verifier binding; judge differs from doer |
| `ROUTE_CONTINUATION` | continuation | continuation-worker | Bounded known-target correction | Frozen seam and identical exact verifier in sprint, result, and provenance |
| `ROUTE_FRONTIER_CODER` (revision fallback) | premium | frontier-coder | Revision is not safely bounded below the premium line | Either continuation precondition missing or mismatched |
| `SEAL_RESULT` | none | none | Deterministic executor transaction | Judge allow plus green exact-verifier evidence |
| `HALT`, `SKIP_ROOM`, `ADVANCE_EPIC`, `COMPLETE_EPIC`, `UNREACHABLE` | none | none | Control outcomes, not agent routes | As enumerated in the table |

No continuation route exists without both mandatory preconditions. The future CPC
binding from CodeCovenant/Cellar may supply an exact verifier, but this package does
not implement or assume that integration.

## 8. Judge-verdict artifact and adapter seam

The artifact schema is `schemas/judge-verdict.schema.json` with:

- output kind `judge_verdict`;
- schema version `frontier-run/judge-verdict-v1`;
- media type `application/vnd.frontier-run.judge-verdict+json`;
- exactly four verdicts: `allow`, `block`, `revise`, `escalate`;
- room, sprint, judged commit, judge model, evidence reference, and rationale.

JSON Schema cannot assert that two model IDs differ or that a digest matches file
bytes. The assembler performs these mandatory contextual checks:

1. verdict room and sprint equal the active room and sprint;
2. `judged_commit` equals candidate provenance and the retained result SHA;
3. `judge_model_id != candidate.doer_model_id`;
4. evidence exists under the sprint OUTPUTS directory and its SHA-256 matches;
5. exactly one verdict artifact binds the candidate.

Unsafe paths, symlinks, missing evidence, digest mismatch, and duplicate bindings
become `input_error`; they are exercised as terminal HALT decisions by the harness.

The adapter is a stubbed protocol, not a model implementation:

```python
class JudgeAdapter(Protocol):
    def judge(self, request: JudgeRequest) -> JudgeVerdict:
        """Return one schema-valid verdict for request.candidate_commit."""
```

`JudgeRequest` contains immutable room/sprint IDs, candidate commit, doer model ID,
declared verifier, verifier outcome/evidence, mission, constraints, and artifact
digests. Adapter selection belongs to dependency injection. The executor rejects
an adapter configured with the doer's model ID before making the call.

Current `attach-output` already accepts the kind generically. The build sprint adds
a Vineyard-style `_validate_judge_verdict` branch which validates before and after
copy, forces the media type/schema version, and applies the contextual bindings.
It must not close the open set of unrelated output kinds.

## 9. Executor mapping and idempotency

The executor is thin and contains no routing judgment:

| Decision | Executor effect |
|---|---|
| `ROUTE_ARCHITECT` | Invoke architect; on a valid frame call `init-sprint` and update the graph cursor transactionally. |
| `ROUTE_FRONTIER_CODER` | Invoke coder in declared isolation; retain only a committed candidate and attach candidate provenance. |
| `ROUTE_JUDGE` | Invoke the distinct judge adapter and attach exactly one bound verdict. |
| `ROUTE_CONTINUATION` | Invoke worker only inside frozen seam; run the exact verifier; retain green candidate or discard isolated candidate. |
| `SEAL_RESULT` | Attach remaining outputs, write result/token records, run `validate --close`; only literal success sets state CLOSED. |
| `HALT` | Upsert auth item, append log event, preserve resumable state, move to next room. |
| `SKIP_ROOM` | Append portfolio traversal event if useful; do not copy block content. |
| `ADVANCE_EPIC` | Atomically set next planned sprint cursor and READY state; do not accept or merge the closed result. |
| `COMPLETE_EPIC` | Mark portfolio complete only when no graph node remains; acceptance still stays human. |
| `UNREACHABLE` | Preserve evidence, upsert protocol-error auth item, move to next room. |

Auth writes use this idempotency key:

```text
(room_id, active_sprint_id, candidate_commit-or-none, reason,
 requested_reserved_action-or-none)
```

An item minimally contains `id`, `status: open`, `room_id`, `sprint_id`, `reason`,
`candidate_commit`, `reserved_action` when applicable, and a human-readable request.
The portfolio stores only `{room_id, item_id}` in `block_refs`; it never copies the
request. Replaying the same HALT reuses the open item and does not append duplicates.

## 10. CLI integration

The later build adds:

```text
frontier-run run-cohort <run-dir> [--once] [--judge-adapter NAME]
```

`--once` evaluates at most one decision per eligible room and is the deterministic
test surface. Without it, the executor repeats ticks until every room is blocked or
the epic is complete. It always validates the portfolio and each room before the
first tick. Validation failure is a halt, never a skip-to-success.

Recommended module seams:

```text
frontier_run/cohort.py
  assemble_room_input(...) -> RoomDecisionInput
  decide_room(input: RoomDecisionInput) -> Decision
  walk_cohort(...) -> Iterable[PlanningEnvelope]

frontier_run/cohort_executor.py
  execute(plan: PlanningEnvelope, context: ExecutionContext) -> ExecutionRecord

frontier_run/judge.py
  JudgeAdapter, JudgeRequest, JudgeVerdict
```

Arthur calls the CLI or the pure `decide_room` API. The pure API receives fully
normalized values and performs no file reads.

## 11. Lifecycle transaction

1. `READY`: choose the first dependency-ready node by declared array order and
   route architecture framing.
2. Executor successfully calls `init-sprint`; current state becomes `ACTIVE`.
3. `ACTIVE` without candidate routes initial construction.
4. A committed candidate plus provenance routes an independent judge.
5. `revise` routes below the premium line only with both continuation predicates;
   `block`/`escalate` writes an auth item and moves on.
6. `allow` plus a green exact verifier returns `SEAL_RESULT`.
7. Executor performs attachment and `validate --close`. Any failure leaves ACTIVE,
   attaches failure evidence, and idempotently upserts a `close_gate_failed` open
   auth item bound to the candidate. The next tick is therefore dominated by the
   existing open block; it never marks green or retries the unchanged seal.
8. A successful close sets state `CLOSED` while retaining the active sprint ID for
   sealed-result inspection. The executor first captures and attaches a preliminary
   close report, adds the named verification record, reruns the final close gate,
   and transitions only on that literal second success.
9. The next tick returns `ADVANCE_EPIC` or `COMPLETE_EPIC`. Advance atomically clears
   the old active sprint, points the portfolio to the next planned node, and sets
   READY. Acceptance, merge, and deployment are not part of this transaction.

This two-tick close makes CLOSED observable and keeps sealing distinct from human
acceptance.

## 12. Backward compatibility

- Room, state, sprint, result, and portfolio schema version strings remain v1.
- `projects[].sprints` is optional; no legacy project property becomes required.
- The project item stays open because the existing schema accepted arbitrary item
  shapes. Strictness applies only inside the opted-in, reserved `sprints`
  extension. Compatibility is guaranteed for the required legacy case with no
  extension; a legacy document that independently used a custom `sprints` key must
  rename that custom metadata before opting into this defined extension.
- The optional sprint continuation object is absent by default. Its absence keeps a
  room valid and merely prevents continuation routing.
- A v1 room with no graph and no judge artifact routes READY/ACTIVE no-candidate as
  before. It fails closed only when a candidate needs evidence the old room cannot
  supply.
- Existing single-sprint, portfolio, Vineyard, and generic output commands retain
  their behavior. Judge-specific validation is additive.

## 13. Verification plan

`validate_design.py` is a standard-library harness. It:

- JSON-parses and structurally checks all three proposed Draft 2020-12 schemas;
- validates positive fixtures and proves structural negatives are rejected;
- proves the legacy no-extension portfolio remains valid;
- checks graph uniqueness, duplicate edges, local reference resolution,
  current-node membership, empty-graph rejection, self-edge rejection,
  acyclicity, PARTIAL/missing-gate blocking, and array-order tie-breaking;
- checks candidate and verdict room/sprint/commit binding, nonblank model IDs,
  judge independence, normalized evidence containment/digest, and duplicate verdict
  rejection;
- builds an actual temporary v1 room, validates it with the production validator,
  and proves READY plus ACTIVE/no-candidate routing while state/sprint statuses differ;
- proves all 30 lifecycle cells exist exactly once, every refinement resolves to a
  terminal Decision with exact shape, and every precedence stage is recognized;
- enumerates reserved-action dominance over all 30 cells;
- checks routing-line invariants and the green/continuation refinement cases.

The repository's existing `python -m unittest tests.test_contracts` is a separate
regression gate. A failed or unavailable command is recorded as failure and cannot
be converted into a passed record.

## 14. Control Law consistency checklist

| Control Law | Status | Why it is not weakened |
|---|---|---|
| 1. Regime isolation | not weakened | Inputs remain room-regime scoped; cross-room dependency edges are forbidden. |
| 2. Source/workspace separation | not weakened | All candidate work stays in declared isolation; canonical checkout is read-only evidence. |
| 3. Resumability | not weakened | Current room state stays in `state.json`; blocks stay in `auth-queue.json`; history stays in logs; candidate evidence is a result output, not a second agenda. |
| 4. Error protocol | not weakened | Red, unavailable, ambiguous, and unreachable inputs fail closed with preserved evidence and one verified next step. |
| 5. Human authority | not weakened | Reserved-action check dominates every cell; executor may seal but cannot accept, merge, deploy, enable, or publish. |
| 6. Evidence over confidence | not weakened | Allow requires a matching green exact verifier and digest-bound evidence; missing or unavailable verification never closes. |

## 15. Build order for the implementation sprint

1. Add data classes, the pure decision core, and table-driven unit/property tests.
2. Add optional portfolio graph parsing and semantic validation.
3. Add candidate-provenance assembly and judge-verdict contextual validation.
4. Add the stub judge adapter and a deterministic fake for tests.
5. Add the thin executor with idempotent auth/log mutations.
6. Add `run-cohort --once`, then loop behavior.
7. Add crash-recovery tests around candidate retention, close, and graph advance.
8. Run existing contracts unchanged plus new compatibility fixtures.

No architecture choice remains delegated to the implementer. Model selection,
acceptance of this design, CPC verifier binding, merge, publication, enablement,
and deployment remain explicitly outside this package and reserved to humans.
