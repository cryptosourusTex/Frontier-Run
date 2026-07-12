# Worker packet template

A released packet is available only when sources, dependencies, decisions,
qualifications, runner adapter, oracle hashes, and write locks all pass:

```bash
python3 scripts/verify_program.py ready PACKAGE_ID
python3 scripts/verify_program.py packet PACKAGE_ID worker
```

For design review only, render a clearly marked non-executable preview:

```bash
python3 scripts/verify_program.py packet PACKAGE_ID worker --preview
```

The worker receives one pinned package, repository-qualified write scopes, exact
five-phase checks, and frozen artifact hashes. It may return only
`READY_FOR_CHECK`; it cannot certify, merge, publish, release, deploy, spend
unapproved compute, choose a reserved product/data/license decision, or execute
generated automation.

Receipts use `schemas/receipt.schema.json`. Operational validation accepts only a
regular file under `evidence/<package>/<candidate>/`, verifies a trusted
attestation, canonical repository/base/candidate ancestry and Git-derived diff,
exact command evidence with retained log bytes, frozen hashes, and no open blocks.
