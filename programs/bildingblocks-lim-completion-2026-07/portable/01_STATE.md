# 01 — STATE

**Program:** BildingBlocks + LIM completion  
**Evidence date:** 2026-07-09  
**Frontier-Run governance SHA:** `7edb89a0acec9ba3659cb0513fd2b547d8f66d68`  
**LIM observed SHA:** `3a0860e847eb9fd3f780ffae1533ef1f2aba8d72`; reviewed SHA remains `OPEN` pending `R-00`  
**BildingBlocks observed SHA:** `03cff2806c4f440e118b94291ebd32251860c651`; reviewed SHA remains `OPEN` pending `R-00`

## Last decision

The 2026-07-09 read-only audit supersedes any older statement that BildingBlocks
is complete or frozen. Older room logs remain historical evidence and must not be
rewritten.

## Built and verified

### LIM

- Deterministic validator and corpus tooling.
- Thirty seed pairs, predominantly synthetic.
- ADR and staged T0–T6 campaign structure.
- Cache-disabled local baseline: 78 tests passed.
- No trained adapter, frozen benchmark, or proven train/fuse/GGUF/serve path.

### BildingBlocks

- Modular schema, solver, CLI, LLM-provider, Blender, control-panel, and CAD
  foundations.
- Useful psychrometric, fluid, solar, and friction calculations.
- Cache-disabled snapshot baseline: 66 tests passed.
- Pre-alpha; key solver, validation, UI, Blender, and export paths are incomplete.

## Specced, not built

- Frontier contracts in `frontier/` are provisional design locks pending `R-00`
  source revalidation and independent frontier review.
- Dependency-ordered lower-tier work packages are indexed in
  `04_INPUTS/work_packages.json`.
- Evidence and receipt verification is implemented by
  `scripts/verify_program.py`.

## Open

- `[PARTIAL — R-00]` All 31 findings have source-bound candidate dispositions and
  the executable bootstrap can test them. A different-family frontier judge must
  independently adjudicate the exact evidence before either reviewed SHA is
  promoted.
- `[BLOCKED — runtime authority]` The native binding can prove local integrity but
  the current sprint/portfolio remain partial and blocked; no external judge anchor
  exists.
- `[OPEN — human decision]` Exact v0.1 product boundary, especially Blender,
  export, control-panel, and component-domain breadth.
- `[OPEN — human decision]` LIM compute budget, base-model authorization,
  standards/data licensing, and real-corpus sources.
- `[OPEN — human to supply]` Authoritative engineering data for any additional
  component families.
