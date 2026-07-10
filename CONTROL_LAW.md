# Control Law

This file governs every Frontier Run room at the immutable commit recorded in
that room's `room.json`. A later commit may govern a later sprint; it does not
retroactively govern an earlier one.

## 1. Regime isolation

Use the primary regime and invariants recorded in `room.json`, `state.json`, and
the active sprint's `CONSTRAINTS.md`. Do not import criteria from another domain
without an explicit cross-regime decision in `auth-queue.json`.

## 2. Source and workspace separation

The canonical checkout is evidence, not a scratchpad. All code-changing work
occurs in the active sprint's declared `git_worktree` or `sandbox`. The canonical
path and isolated path must not be equal, ancestors, or descendants.

Never use an unscoped reset, checkout, clean, or revert against the canonical
checkout. A failed candidate is discarded inside its isolated workspace.

## 3. Resumability

Current truth lives only in `state.json`. History lives only in `log.jsonl`.
Open human blocks live only in `auth-queue.json`. Do not mix current and
historical state in one document.

## 4. Error protocol

On error: halt the affected candidate, isolate the failed assumption, preserve
evidence, update `RESULT.json` and `log.jsonl`, and resume from one verified step.
Never silently patch a failed gate or weaken its assertion.

## 5. Human authority

The reserved actions in `room.json` remain human-only. Analysis and reversible
experiments may continue, but merge, deploy, enablement, publication, and policy
acceptance require an explicit cleared item in `auth-queue.json`.

## 6. Evidence over confidence

A claim is trusted only to the level of its referenced artifact. Unknowns are
recorded as open. A failed or unavailable verifier is not a pass.
