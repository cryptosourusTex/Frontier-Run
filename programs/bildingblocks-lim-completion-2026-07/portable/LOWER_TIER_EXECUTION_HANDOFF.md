# Lower-tier execution handoff

This is the routing contract for completing LIM and BildingBlocks after the
frontier gates pass. It is deliberately dormant: no operational worker packet is
released by this document.

## Release preconditions

Every condition below is mandatory:

1. `R-A-001` candidate and full-suite commands return their registered success
   code against the exact reviewed source commits.
2. The native binding verifies, the controlling sprint is `DONE`, its room is
   closed, its portfolio project and portfolio are complete/closed, no block
   reference remains, and the binding has an external authority anchor.
3. LIM and BildingBlocks `reviewed_sha` values are immutable 40-hex commits.
4. The audition suite, matrix, and oracle lock are frozen.
5. Separate qualified doer and checker actors exist; blocker/high-risk work uses
   different canonical model families.
6. `F-LOCK` has a validated independent `PASS` receipt.
7. Every package dependency has a validated checker `PASS` receipt.

Until then, `packet ... --preview` is the only permitted rendering mode.

## Dispatch order

Release one package at a time within a wave. Parallel work is allowed only when
the router proves repository-qualified write scopes do not overlap.

| Wave | Packages eligible after all listed dependencies pass |
| --- | --- |
| Frontier | `R-01`, `F-01` through `F-07`, then `F-LOCK` in their declared dependency order |
| 1 | `LIM-01`, `LIM-04`, `BB-01`, `BB-03`, `BB-04`, `BB-09`, `BB-12` |
| 2 | `LIM-02`, `BB-02`, `BB-11` |
| 3 | `LIM-03`, `BB-05` |
| 4 | `LIM-05`, `BB-08`, `BB-10`, `X-01` |
| 5 | `LIM-06`, `LIM-07`, `BB-06` |
| 6 | `LIM-08`, `BB-07`, `X-02` |
| 7 | `LIM-09`, `LIM-10` |
| 8 | `LIM-11` |
| 9 | `REL-01` |
| Human publication | `PUB-01` after explicit publication authorization |

The package registry remains authoritative if it differs from this convenience
view; the router must recompute dependencies before each release.

## Worker handoff

For package `<ID>`, the controller runs:

```text
python3 scripts/verify_program.py ready <ID>
python3 scripts/verify_program.py packet <ID> worker
```

Both commands must succeed without `--preview`. The worker receives only:

- exact repository URL and base SHA;
- package objective and immutable finding IDs;
- repository-qualified write scopes;
- frozen artifact hashes and five-phase commands;
- validated dependency receipt digests;
- reserved-human actions and stop/escalation rules; and
- the worker receipt schema.

The worker may return only `READY_FOR_CHECK`; it cannot certify, merge, release,
or modify a frozen artifact.

## Checker handoff

The controller gives the checker a fresh disposable checkout at the worker's exact
candidate SHA and the content-addressed worker receipt. The checker independently
replays baseline-red, positive, negative, candidate, and full-suite evidence. A
checker may return only `PASS`, `FAIL`, or `ABSTAIN` and may not repair the work.

For blocker/high-risk packages, a same-actor or same-canonical-model-family checker
receipt is invalid. Only a validated `PASS` makes the dependent package eligible.

## Escalation

Stop routing immediately on source drift, dependency drift, scope escape, oracle
ambiguity, native-binding mismatch, unexpected network/credential access, a
human-reserved decision, or a negative fixture that no longer rejects for its
specified reason. Record the block in the native room and portable authorization
queue; do not improvise authority.
