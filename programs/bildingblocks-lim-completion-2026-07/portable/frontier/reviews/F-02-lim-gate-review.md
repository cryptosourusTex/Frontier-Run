# F-02 frontier review — LIM gate contract

**Reviewed artifact:** `frontier/LIM_GATE_CONTRACT.md`  
**Original content verdict:** `FAIL`  
**Current formal verdict:** `ABSTAIN`  
**Freshness verdict:** `ABSTAIN`  
**Reason:** the reviewer who found the defects also applied the requested contract
revisions, so judge/doer independence no longer exists for formal certification. The
canonical GitHub source SHA is also not pinned. A different frontier model family must
re-run this review and the frozen oracle before `PASS`.

## Evidence basis

- Local LIM checkout observed at
  `1e81e7afe3410d0995627694a9617fe81a8ba045`; live GitHub-head identity was not
  established.
- Actual source reviewed: `lim_gate/validator.py`, both grammar files,
  `tests/test_gate.py`, `scripts/validate_corpus.py`, corpus manifest, and ADR/build
  documents.
- Executed adversarial probes against that local checkout showed:

```text
empty_success          accepted
trivial_source "."     accepted
unscanned_compliance   accepted
open_project_context   accepted
empty_global_check     accepted
wrong_nested_type      raised TypeError
```

These are baseline-red observations, not assertions about a future implementation.

## Finding disposition in candidate v0.3

| ID | Original blocker | Candidate contract disposition | State |
|---|---|---|---|
| F02-01 | Untrusted output could self-assert an accepted external result | Separate untrusted and trusted-enrichment APIs; payload trust flags never confer authority | addressed in draft |
| F02-02 | Open `project_context.additionalProperties` defeated exhaustive path coverage | All v0.2 objects closed; exact `$ref`/array/string-leaf enumeration specified | addressed in draft |
| F02-03 | Policy classes lacked enforcement semantics | Normative class/action and normalization rules added | addressed in draft |
| F02-04 | Evidence shape, locator grammar, binding, and rights were vague | Closed evidence record, per-source locators, digests, time/version, rights, and claim-local binding specified | addressed in draft |
| F02-05 | Legacy `source` could remain a licensing bypass | Legacy source becomes display-only; migration cannot invent evidence | addressed in draft |
| F02-06 | Compliance claim/check IDs, status, and trust were undefined | Unique reciprocal IDs, untrusted `required` only, and digest-bound trusted result rules added | addressed in draft |
| F02-07 | “Substantive,” “actionable,” and “addresses objective” were gameable | Exact proposal/abstention branches, typed records, references, placeholders, and explicit structural-only assurance added | addressed in draft |
| F02-08 | Pair identity, output compatibility, exclusions, and renames were prose-only | Stable IDs, closed output mapping, rejected-option lane, identity mapping, and objective binding specified | addressed in draft |
| F02-09 | Provenance and corpus pairing were not machine-defined | Closed pair metadata, manifest-path resolution, global logical-stem/ID uniqueness, digests, and rights reconciliation added | addressed in draft |
| F02-10 | Totality had no resource limits or deterministic record schema | Iterative preflight limits, fail-closed internal failure, stable codes/pointers/details/order added | addressed in draft |
| F02-11 | Existing red-team tests could pass for the wrong reason | Frozen frontier oracle requires one-defect fixtures and exact semantic records plus positives | addressed in draft |
| F02-12 | Structured-record return would silently break the current `list[str]` API | Additive v2 APIs plus hardened legacy rendering wrappers specified | addressed in draft |

The machine-readable companion is
`frontier/oracles/lim/GATE_ORACLE_SPEC.json`. It is a candidate specification; fixture
bytes, expected-record manifests, and digests still need to be created outside worker
write scope.

## Required independent re-review

A different frontier judge SHALL:

1. pin the canonical LIM repository URL, branch, and 40-hex SHA;
2. verify the candidate contract against that exact checkout;
3. confirm the v0.2 grammar can express every normative field without open string
   subtrees;
4. attack trusted-context replay, copied provenance, duplicate/dangling IDs, global
   evidence, and positive pending compliance routing;
5. verify the totality limits with cycles, non-JSON Python values, mixed wrong nested
   types, and oversized inputs;
6. verify every negative fixture is otherwise schema-valid and asserts its intended
   `(code, pointer, details)` record;
7. run positive controls to rule out reject-everything behavior;
8. confirm the public compatibility wrapper decision matches actual callers; and
9. issue exactly `PASS`, `FAIL`, or `ABSTAIN` without modifying the reviewed contract.

## Human-open decisions

- when the legacy `list[str]` wrappers may be removed;
- trusted enrichment adapter/authority allowlists and acceptance policy IDs;
- approved internal evidence source types and rights semantics;
- canonical repository/source pins; and
- merge, publication, and release authority.

None of these may be guessed by a lower-tier worker. Until they are either resolved or
explicitly scoped out, dependent implementation remains blocked at the relevant seam.
