# 05 — OUTPUT CONTRACT · LIM execution

For each package emit a clean candidate commit, worker receipt, independent checker
receipt, exact executed command logs/digests, updated state/log, and no target merge.

Core gate:

```bash
python -m pytest -q
python scripts/validate_corpus.py
python scripts/validate_manifest.py
```

Training packages additionally emit artifact/log hashes, frozen score files,
determinism receipts, and rollback metadata. A floor miss is a valid no-ship result.

