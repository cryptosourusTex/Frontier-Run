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

A separate hardened frontier-prerequisite portfolio contains the v2 content-binding
sprint for this publication. Its portable selector carries only run/room/sprint
identity and a SHA-256 digest; all host paths remain outside Git. The initial native
binding was superseded after adversarial review and cannot authorize execution.

The target heads are observed inputs with source-bound candidate revalidation, not
reviewed pins. `R-00` evidence covers all 31 findings, but independent judgment is
still unavailable. Target `reviewed_sha` values therefore remain `OPEN`, all
frontier reviews remain non-PASS, and no lower-tier execution packet may be released.

The intended operational policy is cumulative:

```text
frontier-run validate <room>
AND
verify_program.py ready <logical-package-id>
```

A native Frontier-Run `DONE` is insufficient without the overlay's independently
validated checker receipt. The published verifier now content-binds a selected
native sprint and portable commit, then evaluates runtime authority separately.
The current bound sprint is `PARTIAL`, its portfolio is blocked, and no external
judge attestation exists, so ordinary packet release still fails closed. `PUB-01`
remains a separate human-only action.
