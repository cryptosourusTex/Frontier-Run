# 05 — OUTPUT CONTRACT · Frontier design lock

Emit reviewed/frozen versions of all files under `frontier/`, executable oracle
evidence paths/hashes, distinct architect/checker identities, PASS/FAIL/ABSTAIN
verdicts, and lower-tier frozen seams.

Check:

```bash
python3 scripts/verify_program.py lint
python3 scripts/verify_program.py frontier-status
```

Done means the frontier-status command passes. It does not mean implementation or
human-reserved decisions are complete.

