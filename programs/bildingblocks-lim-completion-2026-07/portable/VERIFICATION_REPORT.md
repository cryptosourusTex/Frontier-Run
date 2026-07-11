# Workroom verification report — 2026-07-11

## Passing checks

| Check | Result |
|---|---|
| JSON syntax for registries, schemas, matrix, locks, reviews, and receipt example | PASS |
| Room/package/finding lint | PASS — 5 rooms, 37 packages, 31 findings |
| Control-plane self-tests | PASS — 11 tests |
| Package-to-matrix ownership | PASS — exact 37-to-37 mapping |
| Dependency graph and unordered write-scope overlap | PASS |
| Receipt example structural validation | PASS |
| Cache, symlink, private-key/token-pattern, and absolute-machine-path scan | PASS |
| LIM target checkout after workroom construction | clean `main...origin/main` |

The self-tests cover unknown receipt versions, `git push --force`, shell and inline
code, wrong working directories, cross-repository scope confusion, nested
publication-path translation, the preview-only release lock, stdin/device receipts,
unsigned operational receipts, and provisional frozen-check execution.

## Expected fail-closed results

| Gate | Expected result | Observed result |
|---|---|---|
| Global frontier lock | BLOCKED | BLOCKED |
| `LIM-01` readiness | BLOCKED | BLOCKED |
| Ordinary `LIM-01` packet release | BLOCKED | BLOCKED |
| Provisional frozen oracle execution | BLOCKED | BLOCKED |
| Unsigned/unretained receipt used operationally | REJECTED | REJECTED |

These are successful safety checks, not project failures. They prove that missing
reviewed target source pins, native binding, independent reviews, human decisions,
protected runner adapters, auditions, or dependency receipts cannot be converted
into a false PASS.

## Remaining external blockers

1. Revalidation of observed LIM head `3a0860e` and BildingBlocks head `03cff280`;
   Frontier-Run governance is pinned at `7edb89a`.
2. Frontier-owned executable adapters/fixture bytes and engineering golden values.
3. Different-family independent PASS reviews for all seven frontier packages.
4. Human product/component, migration, license, model/compute, data, correction, and
   final-publication decisions.
5. Qualified worker/checker identities and actual source-package receipts.

No target implementation was changed. Only the approved draft Frontier-Run
branch/PR may be staged; no merge, release, deployment, training, generated-code
execution, or visibility change is authorized.
