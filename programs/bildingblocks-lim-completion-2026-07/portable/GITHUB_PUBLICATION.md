# GitHub publication handoff

## Target shape

Publish this directory only as a non-authoritative portable planning packet at:

```text
programs/bildingblocks-lim-completion-2026-07/portable/
```

Recommended branch:

```text
workroom/bildingblocks-lim-completion-2026-07
```

Recommended commit:

```text
workroom: stage frontier design and tiered completion plan for BildingBlocks + LIM
```

## Draft-publication gate

1. Verify authenticated access to `https://github.com/cryptosourusTex/Frontier-Run`
   and its default branch.
2. Verify the governance SHA and observed LIM/BildingBlocks heads in
   `04_INPUTS/sources.lock.json`.
3. Run `python3 scripts/verify_program.py lint` and
   `python3 scripts/verify_program.py selfcheck`.
4. Scan for credentials, `.env`, private corpora, standards text, model weights,
   absolute machine paths, caches, build output, and nested source repositories.
5. Publish to a draft branch/PR only. Do not merge, tag, release, deploy, change
   visibility, or release a worker.

After draft publication, the collected `R-00` evidence must pass the protected
runner and independent different-family judgment before reviewed target SHAs are
promoted or any implementation packet is routed.

## Source-repository branch guidance

- LIM: `fix/gate-hardening-v2`, `chore/reproducibility`, `feat/t0-training`.
- BildingBlocks: `fix/core-truth-contracts`, `security/ilogic-escaping`,
  `feat/v0.1-vertical-slice`.
- Source PRs cite their package ID and exact Frontier-Run room commit SHA.
- The bridge is paired: LIM owns the advisory producer; BildingBlocks owns the
  authoritative consumer.

## Current blocker

Frontier-Run governance is pinned and the draft branch contains source-bound `R-00`
candidate evidence. The protected bootstrap and native binding make the next judge
slice executable, but they deliberately do not self-authorize. Publication remains
limited to the existing draft PR. Live rooms and the portfolio remain host-local
because they contain absolute isolation paths; only their content-addressed binding
selector is portable. No merge or worker release is authorized by this document.
