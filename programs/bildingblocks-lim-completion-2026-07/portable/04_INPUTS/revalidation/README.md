# R-00 revalidation evidence

This directory contains source-bound candidate evidence collected on 2026-07-11.
It is not an advancing receipt and does not complete `R-00`.

The exact current heads were inspected without target-source changes. Across the
immutable 31-finding register, 26 findings are confirmed, four changed, and one is
resolved. LIM passed 78 Python tests and 30/30 corpus pairs. BildingBlocks passed
407 Python tests; frontend and Blender gates were not rerun on this host.

Formal status is `EVIDENCE_COLLECTED_NOT_JUDGED`. A narrowly scoped protected
`R-A-001` bootstrap runner and a content-bound native integration are now
implemented as integrity controls. They do not supply authority: the current
candidate still lacks reviewed source pins, frozen auditions, and the required
different-family frontier judge. Therefore:

- target `reviewed_sha` values remain `OPEN`;
- no checker verdict or receipt is issued;
- `R-00` and the frontier-prerequisite native sprint close only as `PARTIAL`; and
- no lower-tier worker packet may be released.

Evidence files contain repository-relative paths only. Command logs are retained
under `logs/` and bound by SHA-256 from the corresponding JSON records.
