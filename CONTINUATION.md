# Continuation Protocol

A continuation worker implements only work below the premium line.

## Preconditions

The worker must have a valid room, a valid active sprint, a frozen extension
seam, an exact verifier command, and an isolated `git_worktree` or `sandbox`.
There is no continuation directly in the canonical checkout.

## Candidate transaction

For each candidate:

1. begin from the declared base or current verified champion inside isolation;
2. change only the frozen seam;
3. capture the patch or candidate commit;
4. run the exact verifier;
5. retain a green candidate or discard the isolated candidate on red;
6. append evidence to `log.jsonl` and usage to `TOKENS.csv`.

Discard means removing or recreating the isolated candidate workspace. It never
means resetting, cleaning, checking out, or reverting the canonical checkout.

Stop and add an item to `auth-queue.json` when new architecture, a new invariant,
a verifier change, or a reserved action is required.
