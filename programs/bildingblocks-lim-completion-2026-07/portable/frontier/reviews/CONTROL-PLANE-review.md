# Independent control-plane review

**Verdict:** FAIL  
**Canonical-source freshness:** ABSTAIN  
**Scope reviewed:** initial workroom scaffold before the v2 hardening pass  
**Files changed by judge:** none

The governance prose was directionally sound and the global frontier gate correctly
remained blocked, but the initial executable controls trusted self-reported receipts.
A fabricated checker PASS, including a claimed `git push --force` and wrong working
directory, was accepted. Package status was not derived from evidence, frontier
packages were deadlocked on the global gate, repository identity was stripped from
write scopes, source pins were only shape-checked, and lower-tier packages could
alter several of their own acceptance oracles.

The v2 remediation must fail closed: receipts must be regular protected files;
source and candidate commits, ancestry, diffs, exact commands, retained logs, oracle
hashes, worker/checker linkage, qualifications, controls/canaries, decisions, and
repository-qualified locks must be independently verified. Frontier packages need
individual reviews plus a final lock. Publication requires a separate exact human
authorization.

This review is not converted to PASS by subsequent edits. A different judge must
review the revised content against pinned canonical sources and issue a new,
content-addressed receipt.
