# Sprint Log — BildingBlocks + LIM Completion

## 2026-07-09 — Read-only audit received; room architecture selected

**Done:** Reconciled the read-only review. LIM baseline: 78 tests passing.
BildingBlocks snapshot baseline: 66 tests passing. No target source changes were
made.

**Decided:** Use an umbrella program plus frontier, LIM, BildingBlocks, and bridge
rooms. Reserve frontier capacity for safety/runtime contracts, adversarial oracles,
and privilege boundaries; route bounded implementation to lower tiers.

**Verified:** The local Reckon room template, Control Law, Sprint Protocol, Harvest,
and representative existing rooms were inspected.

**Open / blocked:** Pin all canonical GitHub SHAs. Human decisions remain for v0.1
scope, LIM compute/licensing, authoritative component data, and publication/merge.

## 2026-07-09 — Frontier-level workroom scaffold built

**Done:** Filled the umbrella 00–06 contract, frontier contracts, work register,
owner cards, routing policy, worker/checker packet renderer, and evidence receipt
validator.

**Decided:** Publication stays blocked until the exact private Frontier-Run
repository and canonical target SHAs are visible to the GitHub connection.

**Verified:** `python3 scripts/verify_program.py lint` passed: 5 rooms, 35
packages, and 31 findings; it correctly reported the three open source pins.

**Open / blocked:** `R-00` GitHub source pinning and independent frontier review.

## 2026-07-10 — Independent adversarial review and fail-closed hardening

**Observed:** Independent LIM, BildingBlocks, and control-plane judges returned
content FAIL and canonical-source ABSTAIN. The initial receipt checker accepted a
fabricated PASS, frontier packages were globally deadlocked, write scopes were not
repository-qualified, and workers could alter several acceptance surfaces.

**Changed:** Revised all load-bearing LIM/BildingBlocks/security/bridge contracts;
added LIM training/eval and BildingBlocks component-scope contracts; rebuilt the
registry as 37 dependency-ordered packages; added `F-LOCK` and `PUB-01`; moved human
decisions and qualifications into machine ledgers; created a five-phase matrix and
provisional oracle lock; and replaced permissive receipts with strict regular-file,
Git-derived, retained-log, frozen-hash, worker-link, role-separation, and trusted-
attestation verification. Ordinary packet release now checks readiness and preview
packets are visibly non-executable.

**Verified:** Room lint passes with 5 rooms, 37 packages, and 31 findings. Nine
control-plane self-tests pass. The example receipt passes shape validation but fails
operational validation; `LIM-01` packet release and global frontier lock both block.

**Open / blocked:** Canonical GitHub access and SHAs, protected runner adapters and
fixtures, independent different-family PASS reviews, frozen auditions, human
product/data/compute/license decisions, and all target implementation receipts.

## 2026-07-11 — Canonical sources connected; native runtime separated

**Done:** Authenticated the canonical private repositories; pinned Frontier-Run
governance at `7edb89a0acec9ba3659cb0513fd2b547d8f66d68`; recorded current LIM and
BildingBlocks heads as observed, not reviewed; and prepared a draft-only program
publication. Created an external portfolio with separate native control, LIM, and
BildingBlocks rooms and isolated worktrees. No target source changed.

**Decided:** Keep native mutable rooms and their host-bound paths outside the
governance repository. Publish this packet only as a non-authoritative overlay.
The intended handoff requires both native Frontier-Run validation and overlay
readiness, but this version remains preview-only until a content-bound integration
enforces that conjunction.

**Verified:** All three native rooms and the portfolio validate. Frontier-Run's 14
tests, the overlay's 11 self-tests, and room lint pass. Readiness fails closed on the
preview-only release lock, open runner adapter, auditions, and frontier
architect/judge qualifications.

**Open / blocked:** `R-00` finding revalidation and reviewed target pins; protected
runner adapters and fixtures; independent different-family PASS reviews; frozen
auditions; human product/data/compute/license decisions; and every worker, merge,
release, deployment, visibility, training, and final-publication action.

## 2026-07-12 — Frontier prerequisites made executable without self-certification

**Done:** Implemented an `R-A-001`-only bootstrap lock, isolated dispatcher,
source-identity runner, frozen positive/baseline/adversarial fixtures, and a
content-bound native-room verifier/generator. Completed the frontier bootstrap form
and dependency-ordered lower-tier handoff contract.

**Verified:** Room lint passes. Thirty-six control/source/native tests pass. The
baseline, positive, and 22 exact-code negative controls pass. The live candidate
reconciles Frontier-Run, LIM, and BildingBlocks, then exits `2` with
`EVIDENCE_VALID_NOT_JUDGED` and `JUDGMENT_REQUIRED`. Every non-R-A-001 check remains
blocked while the global matrix/oracle lock is provisional.

**Decided:** A locally coherent bootstrap or native binding is integrity evidence,
not authority. The selected native sprint must bind this exact portable content
commit, and the selector is the only permitted portable change afterward. The
sprint remains `PARTIAL` until a different-family frontier judge is available.

**Open / blocked:** Target reviewed pins, external judge attestation, frozen
auditions and remaining adapters, `F-LOCK`, all lower-tier packets, and every
human-reserved merge/release/deploy/publish/training action.

**Hardening follow-up:** A final independent attack reproduced ignored Python
bytecode replacement and a pre-snapshot authority-state swap. The verifier now
loads its sibling from stable source bytes, copies native state no-follow before any
JSON parse, validates/authorizes against that private snapshot, and runs Frontier
validators only from a private export of the exact governance commit. Git execution
uses a trusted absolute binary, fixed configuration/environment, disabled
fsmonitor/hooks/replacements, and timeouts. Dedicated regressions prove all four
exploit paths fail closed. A follow-up transitive-import attack is also closed by
running the native gate in a fresh `python -I -S -B` process with a strict JSON
report; ignored sibling bytecode cannot enter its imports. The earlier binding is
superseded by the v2 selector.
