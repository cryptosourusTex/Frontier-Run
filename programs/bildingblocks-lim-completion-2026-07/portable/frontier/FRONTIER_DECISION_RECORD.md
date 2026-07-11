# Frontier decision record — provisional design lock

**Status:** provisional pending `R-00` canonical-source pinning and review by a
different frontier model.  
**Evidence basis:** 2026-07-09 read-only review and executed local baselines.  
**Authority:** technical architecture recommendation; human-reserved decisions
remain listed below.

## Decisions frozen for worker planning

1. **Truthful status is a release invariant.** A stub, validation failure,
   unsupported feature, or non-converged solver may not return a successful status.
2. **LIM validation is a total, fail-closed function.** Any JSON-compatible input
   returns violations; malformed input never raises through the public gate.
3. **LIM text safety is policy-driven, not a hand-maintained list of a few fields.**
   Every schema string path is classified and the build fails when a new path lacks
   policy.
4. **Evidence binds to a specific claim.** One global or empty standards check never
   licenses unrelated compliance language.
5. **Useful abstention is valid; empty success is not.** LIM may abstain, but must say
   what is missing and the next check.
6. **BildingBlocks validates before graph construction.** Duplicate identities,
   missing nodes/ports, and incompatible media fail before NetworkX can infer state.
7. **Parallel connections are first-class.** The canonical graph preserves edge
   identity and ports; a single `DiGraph` overwrite is not acceptable.
8. **Solver results are versioned data.** Backend, CLI, Blender, and control panel
   consume the same contract and distinguish invalid, unsupported, converged,
   non-converged, and failed.
9. **Generated CAD code is a security boundary.** Untrusted values do not become
   executable syntax. Generated automation is never auto-executed.
10. **LIM is advisory.** It cannot mutate a BildingBlocks graph. Registry resolution,
    solver validation, and human approval remain authoritative.
11. **Frontier authors contracts; workers implement.** Critical implementation is
    certified by an independent frontier checker, not by its doer.

## Rejected alternatives

- **Keep adding regex phrases to the LIM validator.** Rejected because omitted paths,
  casing, and phrase variants remain open-ended.
- **Treat any standards check as global authorization.** Rejected because it cannot
  bind evidence to a claim.
- **Continue using `DiGraph` and document one edge per pair.** Rejected because the
  domain model already names ports and can legitimately contain parallel connections.
- **Let the cyclic solver return initial/pass-through states until implemented.**
  Rejected because false success is more dangerous than explicit unsupported status.
- **Use escaping alone for arbitrary iLogic templates.** Rejected. Templates and
  identifiers must be allowlisted; values should travel as typed data wherever
  possible.
- **Merge LIM directly into BildingBlocks.** Rejected because their authority and
  lifecycle semantics differ and histories must remain independent.

## Human decisions still open

- Exact v0.1 product surface, including Blender, CAD/export, control panel, and domain
  breadth.
- Breaking versus additive migration timing for LIM evidence and BildingBlocks result
  schemas.
- LIM base model, compute budget, real-corpus sources, standards policy, and license.
- Authoritative component engineering data.
- Repository publication, merge, release, deployment, and generated-code execution.

## Independent review requirement

The frontier judge must attack each contract using its negative fixtures, identify
under-specified terms, and issue `PASS`, `FAIL`, or `ABSTAIN`. Until that receipt and
`R-00` exist, implementation packages remain queued rather than verified.

