# 03 — CONSTRAINTS · Advisory integration

1. Freeze producer and consumer schema versions and source hashes.
2. Keep epistemic, lifecycle, solver, resolution, and approval statuses separate.
3. Unresolved or ambiguous identity never creates a node.
4. Compliance remains a requested check, not approval.
5. Unit or solver failure blocks promotion.
6. Hash/serialize the graph before and after every pre-approval test; it must match.
7. No live model call in the cross-project merge gate.
8. Corrections enter LIM only with approved provenance/privacy.

