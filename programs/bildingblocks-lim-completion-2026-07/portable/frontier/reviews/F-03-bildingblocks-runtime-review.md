# F-03 review — BildingBlocks runtime contract v0.3

**Verdict:** `ABSTAIN`  
**Content assessment:** ready for a separate frontier-family review after the listed
inputs are pinned.  
**Source freshness:** `ABSTAIN`; the reviewed BildingBlocks snapshot has no canonical
Git SHA.  
**Independence:** this record documents the frontier-judge remediation pass. The same
actor revised v0.3 and therefore does not self-certify `PASS`.

## Evidence reviewed

- `frontier/BILDINGBLOCKS_RUNTIME_CONTRACT.md` v0.3;
- `frontier/oracles/bildingblocks/runtime-policy-v1.json`;
- `frontier/oracles/bildingblocks/solver-result-v1.schema.json`;
- local non-Git BildingBlocks source snapshot recorded in the review evidence;
- original findings `BB-REV-01` through `BB-REV-14`.

## Remediation achieved in v0.3

1. Stable capability and CLI result/exit semantics are now one-to-one; unsupported,
   invalid, non-converged, and failed work cannot return ordinary success
   (`BILDINGBLOCKS_RUNTIME_CONTRACT.md:12-40`).
2. Component intake is total and strict about malformed roots, duplicate YAML keys,
   unsafe YAML features, finite numbers, closed objects, resource limits, semantic
   references, and lifecycle eligibility (`:42-88`).
3. `schema new` has atomic conforming creation or unavailable/no-write behavior and an
   explicit traversal boundary (`:90-104`).
4. IDs, caller-supplied edge identity, exact port descriptors, media/direction/
   cardinality, self-loop policy, connectivity, and `MultiDiGraph` construction are
   specified (`:106-144`).
5. Parallel topology is tied to connection-stream state; node-predecessor aggregation
   cannot qualify as a supported parallel solve (`:146-155`).
6. Unit tokens, dimensions, conversions, finite binary64 behavior, and rounding
   isolation are explicit (`:157-177`).
7. A concrete shared result schema, digest procedure, ordering, promotion rule, and
   adapter invariants replace the prior prose-only result (`:179-209` and companion
   schema).
8. Component equation strings are non-executable; supported behavior dispatch,
   deterministic acyclic traversal, junction refusal, severity ordering, and
   conservation requirements are explicit (`:211-244`).
9. Cyclic update ordering, scaled zero-safe residual, conservation gate, two-iteration
   confirmation, non-converged behavior, and required canaries are explicit
   (`:246-284`).
10. Timezone normalization and nonzero-elevation refusal are deterministic
    (`:286-296`).
11. Wheel/data smoke and conditional local-server bind/health/result/shutdown behavior
    are specified (`:298-325`).
12. Immutable acceptance families and human-reserved product/data decisions are
    separated (`:327-365`).

## Why this review cannot PASS yet

The following are external or separation blockers, not implementation discretion:

1. Pin the canonical BildingBlocks URL, branch, and 40-hex reviewed SHA, then revalidate
   every source reference and changed assumption.
2. Obtain an independent reviewer from a different model family; hash the contract and
   machine policies in that receipt.
3. Human-select the v0.1 surfaces, especially control panel, Blender, CAD/export, and
   cyclic solve.
4. Human-supply or approve the component inventory, equations, constants, provenance,
   golden values, physical tolerances, and warning/failure limits.
5. Decide additive versus breaking migration for mandatory graph IDs/port descriptors
   and solver-result v1.
6. Materialize immutable good/bad fixtures and expected outputs. The policy and result
   schema are frozen semantics, but no engineering golden values were invented during
   this review.

## Independent reviewer attack list

The next reviewer must at least try:

- YAML scalar/list/null roots, duplicate keys, aliases, bool-as-number, NaN/Inf,
  symlink and over-limit inputs;
- `schema new` with absolute paths, separators, `..`, Unicode lookalikes, an existing
  destination, invalid template output, and rename failure;
- duplicate instance/connection IDs, phantom endpoints, absent ports, inferred port
  direction, wrong media, exceeded cardinality, self-loop, disconnected graph, and
  reordered parallel edges;
- two parallel edges whose stream results differ, proving no node-level overwrite;
- flat/nested result mismatch, unknown status/unit, duplicate result IDs, unstable
  ordering/hash, diagnostic last-iterate promotion, and UI/Blender status remapping;
- missing behavior, pass-through behavior, generic junction mixing, failure-threshold
  ordering, unit-equivalent inputs, temperature offsets, and rounding feedback;
- cyclic zero-to-nonzero, unchanged pass-through, oscillation, divergence,
  conservation failure, non-finite values, off-cycle branches, and max iterations;
- equivalent timezone instants, naive datetime, and nonzero elevation;
- clean wheel install and source-tree-independent data loading;
- server bind failure, ready-before-bind, invalid result, path browsing, non-loopback
  binding, signal shutdown, and orphan process.

`PASS` is prohibited until every blocker is evidenced. If authoritative engineering
inputs remain unavailable, the correct outcome is `ABSTAIN` and the affected solver or
product surface remains unavailable.
