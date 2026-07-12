# 06 — LOG · Program control

## 2026-07-09 — Room initialized

**Done:** Built program registry, source lock, queues, and verification entrypoint.  
**Decided:** Stop before target writes until private GitHub sources are pinned.  
**Verified:** Structural lint will be run after all rooms are assembled.  
**Open / blocked:** `R-00`; copied to root `_AUTH_QUEUE.md`.

## 2026-07-11 — R-00 candidate evidence collected

**Done:** Reconciled clean canonical checkouts and revalidated all 31 immutable
findings against LIM `3a0860e847eb9fd3f780ffae1533ef1f2aba8d72` and
BildingBlocks `03cff2806c4f440e118b94291ebd32251860c651`. Recorded 26
confirmed, four changed, and one resolved disposition under
`04_INPUTS/revalidation/`. No target source changed.

**Verified:** LIM passed 78 Python tests and 30/30 corpus pairs. BildingBlocks
passed 407 Python tests. Frontier-Run passed 14 tests. Source identity and logs are
content-addressed in the candidate evidence.

**Decided:** Do not promote either target `reviewed_sha` and do not issue a
receipt. This environment cannot satisfy the different-family frontier-judge rule,
and the protected `R-A-001` runner and native binding remain open.

**Open / blocked:** `R-00` is `PARTIAL`; worker release remains blocked on the
preview-only release lock, protected runner, frozen auditions, architect
qualification, and different-family judge qualification.

## 2026-07-12 — Protected bootstrap and native binding candidate

**Done:** Added the protected `R-A-001` runner/policy/fixtures and content-bound
native integration. Added a completed frontier review form and lower-tier routing
handoff without issuing any worker packet.

**Verified:** Thirty-six self-tests pass; all frozen source controls behave exactly
as declared; the current live candidate remains judgment-required at exit `2`.

**Decided:** Replace the missing-integration hard-lock with concrete native-binding
integrity and authority blockers. Preserve `PARTIAL`, `OPEN` reviewed pins, and
`BLOCKED` worker release.

**Open / blocked:** Different-family judge and authenticated authority, auditions,
remaining runner adapters, `F-LOCK`, and all lower-tier execution.

**Security hardening:** The v2 binding snapshots native state before parsing,
exports validators from the pinned governance commit, bypasses ignored bytecode,
and fixes Git execution. The first binding is superseded and carries no authority.
