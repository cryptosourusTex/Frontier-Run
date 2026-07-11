# 03 — CONSTRAINTS

1. **Pin before write.** Every packet records canonical URL, branch, and full base
   SHA before target-repository edits.
2. **Green at every stop.** Relevant build, typecheck, and tests pass before a
   candidate commit. Broken partial states are not resumable.
3. **No false success.** Placeholder, unsupported, non-converged, invalid, or failed
   behavior returns an explicit non-success result and nonzero CLI exit where
   applicable.
4. **Judge is not doer.** A distinct actor executes the check. Critical work uses a
   different frontier model family or remains human-blocked.
5. **Offline deterministic gates.** No live model call is permitted inside a merge
   gate. Capture once, freeze, and score offline.
6. **LIM fails closed.** Malformed shapes, missing evidence, vacuous evidence,
   unsupported claims, and trivial sources reject without raising.
7. **Corpus pairs carry meaning.** Input and output reconcile identity, exclusions,
   evidence, and minimum useful content.
8. **Graph identity is explicit.** Nodes, ports, and parallel edges cannot be lost
   through overwrite or created from misspellings.
9. **Solver status is contractual.** `solved`, `converged`, `unsupported`, `invalid`,
   and `failed` are distinct states.
10. **Units and time are explicit.** Unit conversions are dimensional; aware
    datetimes normalize to UTC before solar calculations.
11. **Generated code is a security sink.** Untrusted names and values are validated
    and escaped before entering iLogic/VB.NET. Automatic execution is forbidden.
12. **The bridge is advisory-only.** LIM proposes; BildingBlocks remains
    authoritative. No graph mutation occurs before explicit approval.
13. **Frozen seam discipline.** Workers modify only packet-listed paths. A required
    contract or oracle change is an escalation.
14. **No invented engineering data.** Missing component data remains open until an
    authoritative source is supplied.
15. **Reserved lanes hold.** Workers do not merge, release, deploy, publish, spend
    compute, or change visibility.
16. **Append-only trace.** Every meaningful step, check, failure, revert, and
    escalation is appended to the appropriate `06_LOG.md`.

