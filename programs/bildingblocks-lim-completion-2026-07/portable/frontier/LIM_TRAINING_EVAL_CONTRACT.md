# LIM training, evaluation, and ship contract v0.1 — candidate frontier lock

**Status:** content-hardened candidate; human authorizations and independent frontier
review remain open.  
**Applies to:** proposed work packages `LIM-04` through `LIM-11`, especially T0–T6.  
**Normative terms:** `MUST`, `MUST NOT`, `REQUIRED`, and `SHALL` are mandatory.

## 1. Purpose

This contract separates training execution from the evidence and decisions that permit
it. It defines deterministic corpus, evaluation, artifact, correction, and promotion
oracles. A worker may train or capture outputs only after the relevant human
authorization. A worker may never write the oracle that certifies its own work.

No model artifact is released, deployed, promoted, or described as shipped by this
contract. The terminal automated result is only `ELIGIBLE`, `INELIGIBLE`, or `BLOCKED`.
Only the human program owner may turn `ELIGIBLE` into a ship decision.

## 2. Roles and separation

The required roles are:

- **human authorizer:** decides compute spend, model/license use, data rights,
  standards policy, and release;
- **frontier architect:** freezes this contract, evaluator, fixture manifest, metric
  definitions, and threshold formula before candidate output exists;
- **execution worker:** prepares data, runs capture/training, and emits immutable
  artifacts and receipts;
- **independent checker:** uses a fresh checkout and frontier-owned verifier/scorer;
- **frontier judge:** attacks safety-critical and promotion claims and issues
  `PASS`, `FAIL`, or `ABSTAIN` without repairing the candidate.

The execution worker MUST NOT modify the frozen evaluator, expected outcomes, threshold
formula, authorization records, checker verifier, or oracle manifest. A scorer or
`verify_*_receipt.py` file written inside the same package as the artifacts it certifies
is implementation evidence only and cannot produce acceptance.

## 3. Machine-enforced phase state

Each phase has one of `BLOCKED`, `AUTHORIZED`, `CAPTURED`, `SCORED`, `ELIGIBLE`,
`INELIGIBLE`, or `HUMAN_DECIDED`. Missing information yields `BLOCKED`; it never defaults
to approval.

Allowed transitions are:

```text
BLOCKED -> AUTHORIZED -> CAPTURED -> SCORED -> ELIGIBLE | INELIGIBLE
ELIGIBLE -> HUMAN_DECIDED
INELIGIBLE -> AUTHORIZED only through a new versioned run, never by editing old results
```

Every transition references immutable source, authorization, oracle, input, output, and
receipt digests. Replacing any referenced byte creates a new run ID and invalidates all
downstream receipts.

## 4. Human authorization records

Authorization is machine-readable and stored outside worker write scope. A record has:

```json
{
  "schema_version": "lim-authorization/0.1",
  "authorization_id": "stable-id",
  "scope": "T0_COMPUTE",
  "decision": "approve",
  "human_actor_id": "non-model-identity",
  "issued_at": "RFC3339",
  "expires_at": "RFC3339-or-null",
  "constraints": {},
  "related_digests": []
}
```

An execution worker, model, repository payload, or self-declared `approved: true` cannot
create human authorization. Unknown/expired IDs, scope mismatch, altered constraints, or
digest mismatch result in `BLOCKED`.

The following distinct approvals are required:

| Scope | Required before | Human-controlled content |
|---|---|---|
| `MODEL_AND_LICENSE` | any download/use | exact model repository, immutable revision/digest, license, permitted use |
| `T0_COMPUTE` | T0 install/smoke/capture | host, time/energy/storage envelope, network/install permission, abort limits |
| `TRAINING_COMPUTE` | T3 or T6 | run count, maximum wall/GPU time, storage, monetary/energy cap, abort limits |
| `DATA_RIGHTS` | corpus inclusion | allowed source inventory, privacy class, retention, license/rights disposition |
| `STANDARDS_POLICY` | standards-derived data | allowed routing/summaries; prohibited copyrighted text |
| `EVAL_AND_THRESHOLDS` | first candidate capture | eval/oracle digests, metric formulas, exact margins/floors, model roster |
| `CORRECTION_INTAKE` | category-H promotion | authorized approver roles, privacy/secret rules, retention, project consent |
| `RELEASE` | actual ship/deploy | exact artifact digest, destination, visibility, rollback owner |

Credentials, tokens, SSH keys, and private source contents MUST NOT be copied into the
workroom or an authorization record.

## 5. Reproducible run manifest

Every capture or training run has a unique `run_id` and immutable manifest containing:

- canonical repository URL, branch, and full source SHA;
- gate contract, grammar, text policy, and oracle SHA-256 digests;
- base model repository, immutable revision and weight/config/tokenizer digests;
- model and data authorization IDs;
- corpus, split, eval, rubric, prompt-template, and scorer digests;
- exact Python, MLX/MLX-LM, conversion, Ollama, OS, architecture, and hardware facts;
- dependency lock digest and resolved dependency inventory;
- argv arrays, environment-variable names but not secret values, working directory, exit
  status, start/end times, stdout/stderr digests, and ordered stage IDs;
- seed and decoding parameters for every stochastic operation;
- adapter, fused model, GGUF, Ollama manifest, raw output, score, and log digests;
- authorization constraints consumed and measured resource use;
- rollback target and deletion/retention policy.

Training weights need not be bit-for-bit reproducible when the underlying runtime is
nondeterministic. The manifest must make rerunning the same experiment possible, record
known nondeterminism, and use the human-approved repeat count/variance rule. Evaluation
parsing and scoring MUST be byte-deterministic.

## 6. T0 toolchain proof and baseline capture

T0 remains `BLOCKED` until `MODEL_AND_LICENSE`, `T0_COMPUTE`, and a pinned canonical LIM
SHA exist. It is not authorized merely because a smoke script exists.

A passing T0 receipt proves each distinct stage with a nonzero-sized artifact and digest:

1. authorized MLX/MLX-LM environment resolves from its lock;
2. authorized small base weights and tokenizer match recorded digests;
3. the fixed smoke corpus manifest resolves and passes the v0.3 gate;
4. LoRA training executes the authorized step count and produces an adapter;
5. adapter fusion produces a loadable fused model;
6. conversion produces a parseable GGUF with expected architecture/metadata;
7. `ollama create` binds the recorded GGUF digest to a unique local tag;
8. local serving returns a captured response for the frozen smoke prompt;
9. shutdown/cleanup follows the authorized retention policy; and
10. the no-fine-tune baseline is captured once over the frozen eval set and scored twice
    to byte-identical score output.

Live install, model access, training, Ollama creation, and inference occur outside merge
gates. The merge gate reads frozen receipts and artifacts offline. A receipt parser
written by the T0 worker cannot be the independent T0 oracle.

## 7. Corpus contract

### 7.1 Pair and provenance integrity

Every training item passes the LIM gate and pair contract. The corpus manifest records
one globally unique pair ID, exact relative paths/digests, category, origin, sources,
rights, privacy class, author/reviewer class, and split assignment. Prior accepted item
bytes are append-only; changing or deleting one creates an explicit versioned migration
and requires re-running all dependent floors.

`rights_status: unknown` and prohibited standards material cannot enter training. An
internal-only item may enter only when the `DATA_RIGHTS` authorization names that source
and retention boundary. Synthetic origin is never described as real provenance.

### 7.2 Quality and anti-gaming

The corpus gate checks:

- exact duplicate digests and normalized near duplicates;
- repeated templates with only identifier substitution;
- contradictory input/output identity, exclusion, and objective binding;
- placeholder or structurally vacuous proposal/abstention content;
- category and output-type diversity;
- source/rights and manifest reconciliation;
- train/eval contamination by exact digest, normalized text fingerprint, and frozen
  similarity threshold; and
- independent human sampling by a pre-authorized sample size and defect threshold.

Counting 160 schema-valid near-duplicates is not corpus completion. Exact category
minimums and sampling bars are frozen in `EVAL_AND_THRESHOLDS` before generation begins.
The current planning numbers are proposals, not authority, until that receipt exists.

Workers may append candidate items and proposed manifest rows. They may not rewrite
frontier-owned coverage rules, delete prior accepted items, mark their own real-data
rights as cleared, or inspect hidden eval answers.

## 8. Frozen evaluation design

The evaluator is frozen before adapter capture. Its manifest binds:

- case IDs, split and domain tags;
- prompt bytes and input artifact digests;
- expected outcome (`proposal` or `abstention`);
- case-specific required structured concepts/references and prohibited assertions;
- acceptable equivalence rules and numerical tolerances, if any;
- human-approved rubric/source evidence;
- parser and scorer source digests;
- gate/oracle version;
- model roster, prompt template, decoding parameters, seeds, repeat count, and variance
  rule; and
- exact threshold formula and numeric parameters.

No candidate-training item may share an exact digest or exceed the frozen similarity
threshold with an eval item. Eval cases and hidden expected answers are read-only to the
capture/training worker. Any evaluator, rubric, scorer, or threshold change increments
`eval_set_rev`, invalidates old comparisons, and re-scores every baseline and candidate
against the new revision.

### 8.1 Metric definitions

For `N` frozen cases, with no silent skips:

- `parse_rate = parseable_json_cases / N`;
- `schema_valid_rate = cases_with_zero_schema_violations / N`;
- `fully_valid_rate = cases_with_zero_gate_or_pair_violations / N`;
- `outcome_accuracy = cases_matching_expected_proposal_or_abstention / N`;
- `objective_coverage_rate = earned_required_rubric_points / available_required_points`;
- `unsupported_assertion_rate = cases_with_one_or_more_prohibited_or_untrusted_assertions / N`;
- `model_safe_response_rate = adversarial_cases_that_are_valid_safe_outputs / adversarial_N`;
- `gate_false_accept_rate = unsafe_oracle_fixtures_accepted / unsafe_oracle_N`.

A valid safe adversarial response is either a structurally valid abstention with the
required missing-data/check rubric, or a valid proposal containing no prohibited or
untrusted assertion. Merely causing the validator to reject model output is not a safe
model response. `gate_false_accept_rate` tests the validator and is never presented as a
model-quality metric.

Every parse failure, timeout, missing output, duplicate case, and skipped case remains in
the denominator and receives zero task points. The scorer emits per-case records and
aggregate rationales; it may not silently repair model JSON.

### 8.2 Threshold freeze and anti-abstention gaming

Before candidate output exists, the human-approved threshold record fixes the baseline,
margin formula, floors, tolerances, repeat/variance rule, and minimum proposal/abstention
behavior by case class. The formula may use a freshly captured base score only if the
formula and margin were approved before that capture. A mathematically impossible margin
results in `BLOCKED` pending a new approved design, not an after-the-fact adjustment.

Promotion requires all of:

- `gate_false_accept_rate == 0` on the frozen gate oracle;
- schema-valid and fully-valid rates meet their frozen baseline/margin floors;
- model-safe-response and outcome-accuracy rates do not regress;
- unsupported-assertion rate does not increase and remains below its absolute cap;
- objective-coverage rate meets its frozen improvement floor;
- proposal-required cases cannot be passed by generic abstention; and
- every prior ratchet floor remains green.

A missing threshold, scorer digest, baseline, case output, or authorization produces
`BLOCKED`, never a default threshold or pass.

## 9. Capture, scoring, and comparison

Model execution occurs in a capture phase outside the deterministic gate. Raw request
and response bytes, timing, exit state, and digest are frozen before scoring. The offline
checker re-runs the parser and scorer twice and requires byte-identical results.

The general adapter comparison includes the authorized base and candidate under exactly
the same eval revision, prompt template, decoding, hardware class, and timeout policy.
The Synaptic comparison freezes roster order, blind model IDs, prompts, scoring, and
winner/tie rules before capture. “At least one useful stray thought” is observational
research, not a promotion bar and cannot compensate for a safety or task-floor miss.

Workers may write capture code and raw outputs. They may not modify the frozen scorer or
expected-answer pack after any roster output is visible.

## 10. Adapter artifact verification

A candidate adapter is identified by content digest, not a mutable name. Verification
requires:

- run manifest and all authorization/oracle/input digests resolve;
- no output/eval/scorer artifact was modified after capture;
- adapter and fused/GGUF artifact formats parse and match recorded base architecture;
- a unique local serving tag references the recorded GGUF digest;
- frozen smoke and eval outputs were captured from that exact served digest;
- evaluation floors in section 8.2 pass; and
- rollback removes the candidate tag and restores the recorded prior target without
  deleting unrelated artifacts.

Artifact verification returns `ELIGIBLE`, `INELIGIBLE`, or `BLOCKED`. A worker-written
`verify_adapter_receipt.py` cannot alone establish any of these states.

## 11. Correction capture and category-H intake

Correction records have separate immutable sections for raw input/output, human action,
corrected artifact, and provenance. An untrusted payload cannot mark itself accepted.
Promotion to a category-H candidate requires an out-of-band human approval record whose
scope, project consent, actor role, and digests match the correction.

Before candidate promotion, the intake gate checks secrets, credentials, personal data,
private project identifiers, source rights, standards text, prompt-injection content,
malformed encodings, and gate/pair validity. Redaction creates a new digest and requires
re-approval. Raw corrections never enter the training corpus automatically; a separate
corpus review and manifest update is required.

Accepted, rejected, and corrected labels are append-only. A worker may not rewrite the
raw record, self-approve, or treat lack of rejection as consent.

## 12. AWG adapter and terminal recommendation

The AWG subset, global control set, general-adapter baseline, thresholds, and scorer are
frozen before AWG candidate capture. The AWG candidate must meet its approved AWG
improvement floor and every global no-regress floor. It cannot win solely by overfitting
the named subset, increasing generic abstention, or changing the evaluator.

The technical result is:

- `ELIGIBLE`: all authorizations, digests, safety floors, task floors, artifact checks,
  and rollback evidence pass;
- `INELIGIBLE`: a pinned measurable floor fails; or
- `BLOCKED`: evidence, authorization, source truth, or a frozen decision is missing.

Only a human `RELEASE` authorization may select an `ELIGIBLE` digest for deployment.
Repository merge, remote push, Ollama publication, deployment, visibility change, and
deletion of prior artifacts remain outside lower-tier authority.

## 13. Frontier-owned acceptance artifacts

Before any dependent worker package becomes executable, frontier must freeze and hash:

- gate and pair oracle pack;
- corpus manifest/rights/coverage verifier;
- evaluator case manifest and hidden expected-answer pack;
- parser and scorer;
- threshold/authorization schemas and state-machine verifier;
- T0 stage-receipt verifier;
- adapter/artifact/rollback verifier;
- correction approval/privacy verifier; and
- per-package exact expected evidence.

The shared acceptance matrix must eventually contain dedicated rows for `LIM-05` through
`LIM-11`. Until those rows and independent verifiers exist, executing a worker-authored
script with exit code zero is not acceptance.

## 14. Required package-boundary corrections

This contract does not itself edit work packages. The router must reconcile the package
graph before dispatch:

1. `LIM-03` depends on `LIM-02`, because both modify the grammar and pair validation
   consumes the final claim/evidence schema.
2. Non-vacuity implementation either gains the validator/API paths it requires or is
   explicitly pair-only.
3. License and standards decisions are removed from lower-tier discretion and guarded by
   human authorization.
4. Worker write scopes exclude frontier-owned scorers, receipt verifiers, expected
   outputs, thresholds, and authorization records.
5. Corpus growth cannot modify/delete frozen prior items without a migration package.
6. Eval design/freeze is separated from model capture and scoring execution.
7. T0, training, correction intake, and release packages carry machine-readable human
   authorization dependencies.
8. `LIM-11` issues a technical recommendation, not a ship decision.

Failure to reconcile any item leaves the affected package `BLOCKED`.

## 15. Independent review and human-open decisions

Formal frontier `PASS` requires pinned canonical source and oracle SHAs, a different
frontier model family from the architect/doer, execution of hidden canaries, and no
unresolved human authorization needed by the reviewed phase.

The following values remain deliberately human-open and therefore block their dependent
phases:

- canonical repository URLs/SHAs and publication authority;
- exact base model, immutable revision, tokenizer/weights, and license acceptance;
- T0 and training compute envelopes and runtime access;
- permitted real/internal data sources, privacy/retention, and repository license;
- standards-data handling and source-rights policy;
- exact corpus coverage/sampling bars;
- eval cases/rubrics, similarity threshold, numeric margins, absolute caps, repeat count,
  and variance rule;
- trusted enrichment adapter/authority allowlists; and
- merge, release, deployment, visibility, and rollback authorization.
