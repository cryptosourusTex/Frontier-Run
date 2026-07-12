# BildingBlocks + LIM completion program

Status: **R-00 evidence collected but not independently judged; worker release
blocked**.

This directory stages the reviewed completion plan for BildingBlocks and LIM.
It does not publish a live Frontier Run room. The five numbered directories in
`portable/rooms/` use the packet's legacy planning layout and must not be
mistaken for canonical rooms created by Frontier Run.

## Pinned inputs

| Input | Branch | Reference | Meaning |
| --- | --- | --- | --- |
| Frontier-Run | `main` | `7edb89a0acec9ba3659cb0513fd2b547d8f66d68` | Governance version used to create and validate the native rooms |
| LIM | `main` | `3a0860e847eb9fd3f780ffae1533ef1f2aba8d72` | Candidate evidence: 12 confirmed; reviewed pin remains open |
| BildingBlocks | `main` | `03cff2806c4f440e118b94291ebd32251860c651` | Candidate evidence: 9 confirmed, 4 changed, 1 resolved; reviewed pin remains open |

The detailed source lock is `portable/04_INPUTS/sources.lock.json`. The matching
`bildingblocks-lim-completion-2026-07-v6-r00-partial.zip` archive has SHA-256
`91e907b034fc0f6f0ddd5506adbf0f22cb8defe081b7120e3d3bc032661f3841`.

## Runtime shape

The program runs through an external portfolio and three host-local native
rooms:

1. program control and source revalidation;
2. LIM execution; and
3. BildingBlocks execution.

Each native room has its own isolated worktree. The portfolio, rooms, worktree
paths, mutable state, and attached artifacts are intentionally not committed
here because native room contracts contain host-bound absolute paths.
`blueprint.json` records the reproducible, non-authoritative setup description.

## Frontier prerequisite handoff

The protected runner and native integration are bound as follows:

- portable content commit: `ed1b4cbf80bc7d346cf0464479613359b3efbf26`;
- native binding SHA-256:
  `f6f17c5735d955a833eff672e6c23f078ad37348158d1f27eb6821d40aba236d`;
- run: `bildingblocks-lim-frontier-prerequisites-2026-07-v2`;
- room/sprint: `bildingblocks-lim-frontier-prerequisites-hardened` /
  `2026-07-r00-frontier-prerequisites-hardened`; and
- result: integrity valid, `PARTIAL`, not authorized.

The host-local binding artifact and room paths remain outside Git. The committed
selector contains only portable identities and the binding digest. This hardened
v2 binding supersedes the initial binding after ignored-bytecode and native-state
TOCTOU attacks were reproduced and fixed.

## First slice outcome

`R-00` closed `PARTIAL` in all three native rooms. A frontier architect collected
source-bound evidence for all 31 findings: 26 confirmed, four changed, and one
resolved. LIM passed 78 Python tests and 30/30 corpus pairs; BildingBlocks passed
407 Python tests. No target source changed. The target `reviewed_sha` values
remain open because this environment cannot supply the required different-family
frontier judge. `R-A-001` now has a protected bootstrap runner, but its live
candidate correctly returns `JUDGMENT_REQUIRED` rather than self-certifying.

Lower-tier execution remains blocked until all of the following are true:

- all three native rooms and the external portfolio pass Frontier Run
  validation;
- `R-00` has fresh target source locks and revalidation evidence;
- the content-bound native-room integration has a `DONE`/complete/closed run and an
  independently authenticated authority anchor;
- the packet's runner adapters, audition suite, and worker/checker qualification
  gates pass; and
- the frontier design lock (`F-LOCK`) is accepted.

This committed packet remains operationally **preview-only**, but the reason is no
longer a missing integration. Its verifier content-binds live native-room state to
the portable packet and then rejects the current `PARTIAL`, blocked, locally
attested result. Native Frontier Run validation and
`python3 portable/scripts/verify_program.py ready <package-id>` are useful
diagnostics, but neither is an execution release in this version. Merge, release,
deployment, generated-code execution, training, repository visibility changes,
and final publication remain reserved for explicit human or frontier
authorization.

## What is safe to hand off

The templates and repository-qualified scope verifier define the future handoff:
one bounded worker packet at a time, with an exact source SHA, dependency set,
write scope, frozen checks, and independent checker. Nested Frontier-Run Git
paths are translated back to packet-relative workroom scopes before validation.
Workers cannot merge their own changes or weaken an oracle. Operational handoff
requires externally authorized native binding, judged `R-00`, and `F-LOCK`; until
then, the only permitted handoff is `--preview` and the correct state is **no worker
released**. The dormant routing order is recorded in
`portable/LOWER_TIER_EXECUTION_HANDOFF.md`.
