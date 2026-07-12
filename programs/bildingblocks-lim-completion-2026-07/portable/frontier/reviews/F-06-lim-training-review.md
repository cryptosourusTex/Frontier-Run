# F-06 frontier review — LIM training, evaluation, and ship policy

**Reviewed artifact:** `frontier/LIM_TRAINING_EVAL_CONTRACT.md`  
**Original content verdict:** `FAIL`  
**Current formal verdict:** `ABSTAIN`  
**Freshness verdict:** `ABSTAIN`  
**Reason:** the prior workroom contained no executable F-06 contract, and the reviewer
who identified that gap also authored this candidate remediation. Formal certification
requires a different frontier judge, pinned source/oracle SHAs, and human authorization
for the phase being reviewed.

## Original blockers

1. `F-06` promised to freeze training, evaluation, provenance, compute, and ship policy,
   but only a generic decision record and shared matrix existed.
2. There were no dedicated acceptance rows or frozen independent oracles for `LIM-05`
   through `LIM-11`.
3. Several workers could write the same scorer or receipt verifier used by their
   acceptance command, making `return 0` a valid-looking but meaningless result.
4. T0 and later training had prose-only human compute/model authorization.
5. Corpus growth could rewrite the full corpus and its validator/coverage tests.
6. Eval cases, thresholds, model outputs, and scorer could be controlled by the same
   execution lane.
7. Schema-validity optimization could be gamed by vacuous or generic abstention.
8. Correction content could self-assert human approval and enter category H without a
   privacy/rights trust boundary.
9. `LIM-11` could appear to make a ship decision despite release being human-reserved.

## Candidate-contract disposition

| ID | Required control | Candidate disposition | State |
|---|---|---|---|
| F06-01 | Machine-enforced authorization | Eight scoped, out-of-worker human authorization records; missing/expired means `BLOCKED` | addressed in draft |
| F06-02 | Role separation | Architect, worker, checker, judge, and human responsibilities separated; worker-written verifiers are non-authoritative | addressed in draft |
| F06-03 | Reproducible evidence | Immutable run manifest binds source, model, corpus, oracle, environment, commands, artifacts, logs, and rollback | addressed in draft |
| F06-04 | T0 proof | Ten exact stages, nonempty artifact digests, offline receipt verification, and authorized cleanup defined | addressed in draft |
| F06-05 | Corpus integrity | Append-only prior hashes, rights/privacy, duplicates, template repetition, leakage, diversity, and independent sampling defined | addressed in draft |
| F06-06 | Eval freeze | Cases, hidden answers, rubric, scorer, roster, decoding, thresholds, and similarity rule freeze before candidate capture | addressed in draft |
| F06-07 | Deterministic metrics | Exact denominators and formulas distinguish model safety from gate false accepts | addressed in draft |
| F06-08 | Anti-abstention gaming | Expected outcome, objective coverage, proposal-required cases, and unsupported-assertion caps join schema floors | addressed in draft |
| F06-09 | Artifact verification | Content-addressed adapter/fused/GGUF/Ollama evidence and rollback checks defined | addressed in draft |
| F06-10 | Correction trust boundary | Out-of-band human approval, immutable raw/corrected bytes, privacy/rights/injection checks, and no automatic corpus intake defined | addressed in draft |
| F06-11 | Terminal authority | Automated result limited to `ELIGIBLE`, `INELIGIBLE`, or `BLOCKED`; actual release requires human authorization | addressed in draft |
| F06-12 | Package graph/scope | Required dependency, oracle-ownership, corpus, eval, authorization, and naming corrections explicitly listed | addressed in draft; shared package file not changed in this task |

The machine-readable companion is
`frontier/oracles/lim/TRAINING_ORACLE_SPEC.json`. The shared acceptance matrix and work
packages were intentionally outside this task's write scope and therefore still need a
separate reconciliation change before any dependent package is dispatched.

## Required independent re-review

A different frontier judge SHALL:

1. confirm all source, model, data, evaluator, and oracle digests are pinned;
2. verify authorization records are outside every execution-worker write scope and
   cannot be synthesized from repository content;
3. inject missing, expired, mismatched, and payload-copied authorization records and
   require `BLOCKED`;
4. prove a worker cannot modify the scorer, threshold, expected answers, or verifier
   that certifies its own package;
5. attack corpus duplication, train/eval leakage, rights drift, and self-cleared
   provenance;
6. verify all metric denominators retain parse failures, timeouts, missing outputs, and
   duplicates;
7. test generic-abstention gaming on proposal-required cases;
8. verify raw model capture is immutable before deterministic scoring;
9. test correction self-approval, redaction without re-approval, secret/PII content, and
   automatic intake attempts;
10. verify `ELIGIBLE` cannot trigger merge, release, publish, serve, or deletion; and
11. issue exactly `PASS`, `FAIL`, or `ABSTAIN` without modifying the candidate contract.

## Human-open decisions blocking execution

- exact base model, immutable revision/digests, tokenizer, and license acceptance;
- T0 and training compute/network/storage envelopes and abort criteria;
- allowed real/internal source inventory, rights, privacy, retention, and repository
  license;
- standards-data handling and permitted summaries;
- exact corpus coverage and independent-sampling bars;
- eval cases/rubrics, similarity threshold, numeric margins, absolute safety caps,
  repeat count, and variance rule;
- trusted external adapter/authority allowlists;
- correction approver roles and project consent; and
- merge, release, deployment, visibility, and rollback authority.

Until those decisions and the shared package/matrix reconciliation exist, F-06 and its
dependent worker packages remain `BLOCKED`, regardless of a local script's exit code.
