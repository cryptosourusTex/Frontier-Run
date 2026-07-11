# Independent checker packet template

Render the authoritative packet from the registry:

```bash
python3 scripts/verify_program.py packet PACKAGE_ID checker
```

Use `--preview` only to inspect a blocked packet; it is never an execution release.

The checker must differ from the worker. For blocker/security/validation-oracle or
solver work, it must be a different frontier model family or a qualified human.

The checker uses a fresh disposable checkout, verifies scope and frozen hashes,
reproduces baseline-red, runs good/bad canaries, runs every acceptance command, and
issues exactly `PASS`, `FAIL`, or `ABSTAIN`.

The checker does not repair the candidate. A failure becomes a revision package.
