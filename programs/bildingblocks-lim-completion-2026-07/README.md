# BildingBlocks + LIM completion program

Status: **source revalidation required; worker release blocked**.

This directory stages the reviewed completion plan for BildingBlocks and LIM.
It does not publish a live Frontier Run room. The five numbered directories in
`portable/rooms/` use the packet's legacy planning layout and must not be
mistaken for canonical rooms created by Frontier Run.

## Pinned inputs

| Input | Branch | Reference | Meaning |
| --- | --- | --- | --- |
| Frontier-Run | `main` | `7edb89a0acec9ba3659cb0513fd2b547d8f66d68` | Governance version used to create and validate the native rooms |
| LIM | `main` | `3a0860e847eb9fd3f780ffae1533ef1f2aba8d72` | Observed current head; findings are not yet revalidated against it |
| BildingBlocks | `main` | `03cff2806c4f440e118b94291ebd32251860c651` | Observed current head; findings are not yet revalidated against it |

The detailed source lock is `portable/04_INPUTS/sources.lock.json`. The matching
`bildingblocks-lim-completion-2026-07-v5-preview-only.zip` archive has SHA-256
`f0db2b1a78dba20d133188c763e89e9671382b929565510a1858beeb66f6dcec`.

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

## First executable slice

`R-00` is the only active native slice. A frontier architect owns it and a
different frontier judge checks it; mechanical source collection may be
delegated, but finding judgment may not. It pins canonical target truth and
revalidates every review finding against the observed LIM and BildingBlocks
heads. A finding must be marked confirmed, changed, or resolved with fresh
source references. No implementation package may be routed from stale findings.

Lower-tier execution remains blocked until all of the following are true:

- all three native rooms and the external portfolio pass Frontier Run
  validation;
- `R-00` has fresh target source locks and revalidation evidence;
- a content-bound native-room release integration is implemented and
  independently reviewed;
- the packet's runner adapters, audition suite, and worker/checker qualification
  gates pass; and
- the frontier design lock (`F-LOCK`) is accepted.

This committed packet is deliberately **preview-only**. Its verifier always
refuses ordinary packet release because it does not yet bind live native-room
state to overlay evidence. Native Frontier Run validation and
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
requires the native binding, `R-00`, and `F-LOCK`; until then, the only permitted
handoff is `--preview` and the correct state is **no worker released**.
