# Workroom verification report — 2026-07-12

## Passing checks

| Check | Result |
|---|---|
| JSON syntax for registries, schemas, matrix, locks, reviews, and receipt example | PASS |
| Room/package/finding lint | PASS — 5 rooms, 37 packages, 31 findings |
| Control-plane, R-A-001, and native-binding self-tests | PASS — 36 tests |
| Package-to-matrix ownership | PASS — exact 37-to-37 mapping |
| Dependency graph and unordered write-scope overlap | PASS |
| Receipt example structural validation | PASS |
| Cache, symlink, private-key/token-pattern, and absolute-machine-path scan | PASS |
| LIM target checkout after workroom construction | clean `main...origin/main` |

The self-tests cover unknown receipt versions, unsafe commands, cross-repository
scope confusion, nested publication-path translation, stdin/device receipts,
unsigned operational receipts, the provisional bootstrap boundary, Python startup
isolation, exact 31-finding coverage, 22 adversarial source-identity mutations,
native selector ancestry, symlink/hardlink rejection, and before/after tamper checks.
They also reproduce and reject unchecked ignored-bytecode substitution, malicious
`PATH`/Git fsmonitor execution, duplicate native JSON keys, and transient
pre-snapshot authority-state swaps.

## Expected fail-closed results

| Gate | Expected result | Observed result |
|---|---|---|
| Global frontier lock | BLOCKED | BLOCKED |
| `LIM-01` readiness | BLOCKED | BLOCKED |
| Ordinary `LIM-01` packet release | BLOCKED | BLOCKED |
| Non-R-A-001 provisional oracle execution | BLOCKED | BLOCKED |
| R-A-001 baseline/positive/negative controls | PASS | PASS |
| R-A-001 candidate/full suite | JUDGMENT_REQUIRED | BLOCKED (exit 2) |
| Unsigned/unretained receipt used operationally | REJECTED | REJECTED |

These are successful safety checks, not project failures. They prove that missing
reviewed target source pins, independent native-binding authority, independent
reviews, human decisions, remaining protected runner adapters, auditions, or
dependency receipts cannot be converted into a false PASS.

## Remaining external blockers

1. Different-family judgment of the collected revalidation for LIM `3a0860e` and
   BildingBlocks `03cff280`; Frontier-Run governance is pinned at `7edb89a`.
2. Frontier-owned executable adapters/fixture bytes and engineering golden values
   for every package after `R-A-001`.
3. Different-family independent PASS reviews for all seven frontier packages.
4. Human product/component, migration, license, model/compute, data, correction, and
   final-publication decisions.
5. Qualified worker/checker identities, an externally anchored native binding, and
   actual source-package receipts.

No target implementation was changed. Only the approved draft Frontier-Run
branch/PR may be staged; no merge, release, deployment, training, generated-code
execution, or visibility change is authorized.
