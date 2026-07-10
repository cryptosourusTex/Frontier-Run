# Sprint Protocol

## Frame

Name one gap and one falsifiable success criterion in both `sprint.json` and
`MISSION.md`. Put hard, regime-grounded constraints in `CONSTRAINTS.md`. Record
the project base commit, governance commit, isolation mode, isolated path, and
branch in `sprint.json`.

Run `python -m frontier_run validate <room>` before work begins.

## Work

Work only inside the declared isolated path. Keep the source base fixed. Each
candidate must be attributable to a patch or commit and must run the declared
verification command. Use an independent adversarial check for load-bearing
artifacts.

## Close

`RESULT.json` is the authoritative result. It records:

- exact landing repository, branch, base commit, and resulting commit;
- the pinned Frontier Run governance commit;
- isolation evidence;
- verification commands, outcomes, and evidence paths;
- continuation seam and gate when continuation is required;
- token totals, open issues, human-reserved actions, and next step.

`python -m frontier_run validate <room> --close` must pass before DONE is
credible. The validator rejects mutable refs, overlapping workspaces,
placeholders, missing evidence, and red or unavailable close-out gates.

## Harvest

Harvest only from the landing point declared in `RESULT.json`. Compare the base
and result commits before integration. Preserve history. Human-reserved actions
remain reserved during harvest.
