# Frontier work form

Copy one section per `F-*` package. The frontier architect writes the decision;
a different frontier judge attacks it.

The completed infrastructure form for the pre-execution source gate is
`frontier/R00_BOOTSTRAP_REVIEW.md`. Its `ABSTAIN` is intentional: the available
reviewers share the architect's model family and cannot certify the handoff.

## Identification

- Frontier package ID:
- Project:
- Architect actor/model family:
- Independent reviewer actor/model family:
- Pinned source SHA(s):

## Why this is above the premium line

- Coupled constraints:
- Cost of a wrong decision:
- Why a known-correct template is insufficient:

## Inputs and authority

- Authoritative files:
- Known conflicts:
- Genuine unknowns:
- Human-reserved portion:

## Decision to freeze

- Normative contract:
- Rejected alternatives and why:
- Backward-compatibility/migration rule:
- Honest failure/unsupported behavior:

## Adversarial proof

- Known-good fixture:
- Known-bad fixture:
- Mutation/fuzz cases:
- Exact executable oracle:
- Baseline-red evidence:

## Lower-tier handoff seam

- Frozen files/interfaces and hashes:
- Worker-allowed paths:
- Required positive checks:
- Required negative checks:
- Stop/escalate conditions:
- Definition of a clean candidate:

## Independent review

- Verdict: `PASS | FAIL | ABSTAIN`
- Executed evidence:
- Required revisions:
- Human decision still open:

After a valid independent review, route bounded implementation according to
`LOWER_TIER_EXECUTION_HANDOFF.md`; never infer release from this blank form.
