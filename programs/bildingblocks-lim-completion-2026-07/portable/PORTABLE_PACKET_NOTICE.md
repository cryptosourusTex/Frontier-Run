# Portable planning packet — not a live Frontier-Run room

This directory is a content-addressed design and verification overlay. Its numbered
Reckon files are retained as review history; they are **not** canonical Frontier-Run
room state and must not be copied to `Frontier-Run/rooms/`.

Live operation uses three repository-bound Frontier-Run v1 rooms in a host-local
control workspace:

1. program control, pinned to Frontier-Run governance commit
   `7edb89a0acec9ba3659cb0513fd2b547d8f66d68`;
2. LIM, observed at `3a0860e847eb9fd3f780ffae1533ef1f2aba8d72`;
3. BildingBlocks, observed at `03cff2806c4f440e118b94291ebd32251860c651`.

The target heads are observed inputs, not reviewed findings. The first active slice
is `R-00` source revalidation. Until it passes, target `reviewed_sha` values remain
`OPEN`, all frontier reviews remain non-PASS, and no lower-tier execution packet may
be released.

The intended operational policy is cumulative:

```text
frontier-run validate <room>
AND
verify_program.py ready <logical-package-id>
```

A native Frontier-Run `DONE` is insufficient without the overlay's independently
validated checker receipt. This published verifier does not yet bind those two
evidence systems, so it is hard-locked to preview-only mode and always refuses an
ordinary packet release. A frontier-reviewed, content-bound native integration is
required before that lock may change. `PUB-01` remains a separate human-only action.
