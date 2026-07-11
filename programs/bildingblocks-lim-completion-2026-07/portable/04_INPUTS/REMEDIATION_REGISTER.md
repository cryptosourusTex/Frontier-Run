# Remediation register

## Completion target

- **BildingBlocks:** a clean install can initialize, validate, load, solve, and
  display one versioned golden system. Invalid, unsupported, and non-converged
  systems report truthful status. Blender/CAD/export features work with receipts or
  are explicitly unavailable.
- **LIM:** gates fail closed, corpus pairs are useful and traceable, T0–T6 are
  reproducible, and a promoted adapter meets frozen safety and quality floors.
- **Cross-project:** LIM is a versioned advisory layer. BildingBlocks remains the
  authoritative registry, solver, visualization, and approval runtime.

The machine-readable source of truth is `work_packages.json`; the review-to-package
coverage map is `review-findings.json`.

## Stage 0 — establish truth

| Package | Owner tier | Outcome |
|---|---|---|
| `R-00` | Frontier architect + different frontier judge; mechanical collection may be delegated | Pin canonical URLs/SHAs and revalidate every finding |
| `R-01` | Lower tier | Locked clean environments, package builds, and CI receipts |

## Stage 1 — frontier design lock

| Package | Frontier decision |
|---|---|
| `F-01` | Meaning of complete, supported surfaces, truthful status and CLI semantics |
| `F-02` | LIM fail-closed safety, evidence binding, useful output, and pair oracle |
| `F-03` | BildingBlocks graph, units, state, convergence, and numerical oracles |
| `F-04` | Versioned advisory bridge and privilege boundary |
| `F-05` | Generated-code, schema-integrity, secrets, and execution trust model |
| `F-06` | LIM training/evaluation/data/compute/ship policy |
| `F-07` | Minimum component/domain coverage and truthful product claims |

Frontier work writes contracts and adversarial oracles only. It does not implement
target code. A different frontier model reviews each package.

## Stage 2 — lower-tier core execution

### LIM

| Package | Outcome |
|---|---|
| `LIM-01` | Validators never raise on malformed JSON-compatible values |
| `LIM-02` | Exhaustive text policy; scoped evidence; source and identifier hardening |
| `LIM-03` | Minimum-useful-output and semantic input/output pair validation |
| `LIM-04` | Accurate manifest/provenance plus reproducible onboarding, license, and CI |

### BildingBlocks

| Package | Outcome |
|---|---|
| `BB-01` | Real schema validation and nonzero failure exits |
| `BB-02` | Explicit topology, ports, edge identity, and no phantom nodes |
| `BB-03` | Safe typed iLogic generation, honest integrity claims, effective security tests |
| `BB-04` | Complete install package and truthful unsupported commands |
| `BB-05` | Canonical registry lookup, units, solver result, and config plumbing |
| `BB-06` | Executed acyclic golden vertical slice |
| `BB-07` | Real cyclic solver and honest convergence/non-convergence |
| `BB-08` | Correct severity, UTC handling, elevation contract, and engineering edges |
| `BB-09` | Validated intents and effective per-task model routing |

## Stage 3 — product and training execution

| Package | Outcome |
|---|---|
| `BB-10` | Buildable control panel and real local serve lifecycle |
| `BB-11` | Human-selected Blender/CAD/export scope implemented or explicitly deferred |
| `BB-12` | Authoritative minimum component library; documentation matches coverage |
| `LIM-05` | T0 train → fuse → GGUF → Ollama smoke and deterministic rebaseline |
| `LIM-06` | Corpus v1 coverage/provenance floors |
| `LIM-07` | Frozen eval v1 and precommitted thresholds |
| `LIM-08` | General adapter with frozen dual-floor verdict |
| `LIM-09` | Frozen Synaptic comparison |

## Stage 4 — integration and learning

| Package | Outcome |
|---|---|
| `X-01` | Advisory-only producer/consumer bridge |
| `X-02` | Deterministic offline cross-project gate and non-mutation proof |
| `LIM-10` | Human-corrected, provenance-aware correction capture |
| `LIM-11` | AWG adapter and explicit ship/no-ship verdict |

## Stage 5 — release

`REL-01` runs clean-clone project gates, the cross-project golden journey, security
checks, documentation/capability reconciliation, receipt verification, and Reckon
Harvest. It produces a release recommendation only. The human decides whether to
merge, tag, release, deploy, or publish.

## Worker protocol

1. Confirm pinned base SHA and passing dependency receipts.
2. Change only rendered packet paths; never alter a frozen oracle or contract.
3. Add the regression case before or with the implementation.
4. Run exact argument-array commands and record stdout/stderr digests.
5. Commit a clean candidate and report `READY_FOR_CHECK`, never `PASS`.
6. The independent checker uses a fresh checkout, reproduces baseline-red and
   candidate-green, and returns `PASS`, `FAIL`, or `ABSTAIN`.
7. A frozen-seam conflict, ambiguous oracle, reserved decision, or two failed repair
   cycles routes back to frontier/human review.

## Safe parallelization

- LIM core and BildingBlocks core may proceed in parallel after their respective
  frontier contracts pass.
- Workers do not coordinate or share mutable state.
- The router rejects concurrently ready packages with overlapping write scopes.
- Shared schema/solver modules serialize even when package dependencies otherwise
  allow parallel work.
- Training does not mutate corpus or eval inputs after thresholds are frozen.
- The bridge opens only after both project contracts and registry/result schemas are
  green.
