# 05 — OUTPUT CONTRACT · Program control

Emit:

1. pinned source lock and revalidated findings;
2. dependency-ready packet assignments;
3. validated receipts and status transitions;
4. append-only block queue and logs;
5. `RESULT.md` plus completed `HARVEST.md` at terminal review.

Check: `python3 scripts/verify_program.py lint`.

Done means every required package has an independent receipt and the human has a
decision-ready harvest. It does not mean merge/release occurred.

