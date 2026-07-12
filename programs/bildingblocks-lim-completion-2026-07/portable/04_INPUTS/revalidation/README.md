# R-00 revalidation evidence

This directory contains source-bound candidate evidence collected on 2026-07-11.
It is not an advancing receipt and does not complete `R-00`.

The exact current heads were inspected without target-source changes. Across the
immutable 31-finding register, 26 findings are confirmed, four changed, and one is
resolved. LIM passed 78 Python tests and 30/30 corpus pairs. BildingBlocks passed
407 Python tests; frontend and Blender gates were not rerun on this host.

Formal status is `EVIDENCE_COLLECTED_NOT_JUDGED`. The protected `R-A-001` runner,
content-bound native release integration, auditions, and required different-family
frontier judge are unavailable. Therefore:

- target `reviewed_sha` values remain `OPEN`;
- no checker verdict or receipt is issued;
- `R-00` closes only as `PARTIAL` in the host-local native rooms; and
- no lower-tier worker packet may be released.

Evidence files contain repository-relative paths only. Command logs are retained
under `logs/` and bound by SHA-256 from the corresponding JSON records.
