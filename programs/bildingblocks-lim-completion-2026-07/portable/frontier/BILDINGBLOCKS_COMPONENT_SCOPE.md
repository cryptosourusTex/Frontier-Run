# BildingBlocks v0.1 component and product scope — human decision required

**Owner package:** `F-07`  
**Decision dependencies:** `D-BB-SURFACE`, `D-BB-COMPONENTS`  
**State:** BLOCKED; this file is a decision form, not an authorization.

No worker may select the advertised v0.1 product surface or invent authoritative
engineering data. The human owner must replace each `OPEN` value below with an exact
choice and bind the decision receipt to this file's digest.

## Product surfaces

| Surface | Decision | Required evidence when supported | Required behavior when unavailable |
|---|---|---|---|
| Python library | OPEN | import/install/contract/solver gates | nonzero unsupported result and no side effect |
| CLI schema/solve | OPEN | clean-install positive and negative journeys | nonzero unsupported result |
| Local server | OPEN | dynamic port, health, result load, shutdown, orphan check | nonzero unsupported result; no process |
| Control panel | OPEN | build and frozen browser journey | not advertised or linked |
| Blender adapter | OPEN | pinned version journey and result-contract conformance | no artifact; explicit unavailable |
| Inventor/CAD export | OPEN | approved Windows/Inventor journey and execution boundary | no code/artifact/automation; explicit unavailable |
| Voice/LLM routing | OPEN | offline deterministic routing and malformed-input gates | no network; explicit unavailable |

`supported` requires the listed executable gate on a named platform/version.
`experimental` is not a substitute for an unavailable status. Documentation, CLI
help, package metadata, and UI navigation must match the selected state exactly.

## Component inventory

The owner must approve a closed list. Each row requires a stable ID, lifecycle,
version, authoritative data source, rights state, content digest, ports/media,
parameter schemas and units, equations/behavior, validity domain, and uncertainty.

| Component ID | Lifecycle | Version | Data source/digest | Rights | Solver behavior | Decision |
|---|---|---|---|---|---|---|
| OPEN | OPEN | OPEN | OPEN | OPEN | OPEN | OPEN |

Only `published` components with accepted provenance may be resolved or solved.
Draft/reviewed/deprecated components may be inspected but are ineligible for the
v0.1 golden solve. A package may not pass by weakening the inventory, substituting
synthetic engineering values, or changing lifecycle state.

## Boundary components and golden systems

The human-approved inventory must include all sources, sinks, boundaries, and
pass-through elements referenced by frozen golden systems. Every instance must
resolve to a non-empty component schema. Golden expected values must cite their
equations, inputs, unit conversions, tolerance rationale, reviewer, and digest.

## Release rule

`F-07` remains ABSTAIN/BLOCKED until both human decisions are exact, signed, and
content-bound. `BB-12`, then `BB-06`/`BB-07`, remain blocked behind it. A lower-tier
worker cannot satisfy this package by writing a permissive test or documentation.
