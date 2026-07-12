# BildingBlocks + LIM Completion Workroom

This is a verification-first Frontier/Reckon workroom for completing BildingBlocks
and LIM without letting an implementation agent choose its own oracle, product scope,
data rights, or success claim.

The frontier architect owns contracts and protected runners; bounded lower-tier
workers own only repository-qualified implementation paths; independent checkers own
verification; the human retains product, component data, model/compute, corpus,
license, publication, merge, release, deployment, and automation decisions.

## Current state

The workroom is a provisional, fail-closed scaffold. Frontier-Run is pinned at
`7edb89a`; all 31 findings have source-bound candidate dispositions at the current
LIM and BildingBlocks heads. The `R-A-001` bootstrap and native binding can now
verify integrity, but same-family agents cannot certify their own revisions and no
different-family judge is available. See `PORTABLE_PACKET_NOTICE.md`: this
directory is a planning overlay, not a live Frontier-Run room. No target source
changed.

## Start here

```bash
python3 scripts/verify_program.py lint
python3 scripts/verify_program.py selfcheck
python3 scripts/verify_program.py frontier-status
python3 scripts/verify_program.py native-binding-status R-00
```

To inspect a future handoff without releasing it:

```bash
python3 scripts/verify_program.py packet LIM-01 worker --preview
python3 scripts/verify_program.py packet LIM-01 checker --preview
```

The actual release path is deliberately stricter:

```bash
python3 scripts/verify_program.py ready LIM-01
python3 scripts/verify_program.py packet LIM-01 worker
python3 scripts/verify_program.py receipt evidence/LIM-01/<candidate>/checker.json
```

Today, `ready` and packet release return blocked. Do not bypass that by copying a
preview into an executor.

## Order of operation

1. Keep the exact private repositories connected and reproduce the protected
   `R-A-001` controls/candidate against the recorded heads.
2. Have a genuinely different-family frontier judge adjudicate the exact evidence,
   packet commit, bootstrap lock, and native binding; promote reviewed SHAs only
   from an authenticated verdict.
3. Resolve only the human decisions needed for the selected v0.1 boundary.
4. Complete the seven `F-*` contracts, fixtures, and protected runner adapters.
5. Have a different frontier model family issue one source-and-hash-bound review per
   contract; then pass `F-LOCK`.
6. Freeze auditions and qualify named workers/checkers.
7. Release one ready package at a time. A worker returns `READY_FOR_CHECK`; only its
   assigned independent checker may return `PASS`.
8. Run `REL-01`; publication is a separate exact human-authorized `PUB-01` action.

The dependency-ordered dormant worker/checker seam is documented in
`LOWER_TIER_EXECUTION_HANDOFF.md`.

## Program rooms

| Room | Purpose | Opens when |
|---|---|---|
| `00-program-control` | Source truth, decisions, routing, terminal evidence | Now, read-only/provisional |
| `10-frontier-design-lock` | Contracts, immutable oracles, independent reviews | `R-00` passes |
| `20-lim-execution` | Gate, corpus, evaluation, and training packages | `F-LOCK` and relevant decisions pass |
| `30-bildingblocks-execution` | Schema, graph, solver, security, and product packages | `F-LOCK` and relevant decisions pass |
| `40-advisory-integration` | Digest-bound advisory bridge and offline journey | Both project cores pass |

The workroom contains no credentials, model weights, standards text, or private
corpora. Canonical source repositories remain sovereign.
