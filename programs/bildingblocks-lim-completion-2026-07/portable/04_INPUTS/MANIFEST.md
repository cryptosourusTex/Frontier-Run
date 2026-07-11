# 04 — INPUTS · MANIFEST

| Input | Purpose | Status |
|---|---|---|
| `sources.lock.json` | Canonical URLs, branches, SHAs, and baseline commands | Governance and observed heads present; 2 reviewed SHAs open |
| `review-findings.json` | Immutable 2026-07-09 finding IDs and package coverage | Present; hash-locked |
| `work_packages.json` | Repository-qualified dependency/tier router source of truth | Present; 37 packages |
| `REMEDIATION_REGISTER.md` | Human-readable full program register | Present |
| `../frontier/ORACLE_LOCK.json` | Normative contract/schema/oracle digests | Provisional; adapters/reviews open |
| `../control/decisions.json` | Content-bound human authorization ledger | Present; decisions open |
| `../control/auditions.json` | Lane-specific worker/checker qualifications | Present; suite open |
| LIM repository | Authoritative LIM source | `main` observed at `3a0860e847eb9fd3f780ffae1533ef1f2aba8d72`; review open |
| BildingBlocks repository | Authoritative application source | `main` observed at `03cff2806c4f440e118b94291ebd32251860c651`; review open |
| Frontier-Run repository | Publication target and protocol source | `main` governance pinned at `7edb89a0acec9ba3659cb0513fd2b547d8f66d68` |
| Reckon Control Law / Sprint Protocol / Harvest | Local protocol references used to build this room | Present locally; vendor or link on publish |
| Historical `BildingBlocks_BOM LIM` room | Prior campaign evidence only | Present; superseded as current state |
| Authoritative component data | Additional component families | `[OPEN — human to supply]` |
| LIM standards/data policy | What may be stored, routed, and trained on | `[OPEN — human decision]` |
| LIM compute envelope | Hardware/model/time abort criteria | `[OPEN — human approval]` |

## Authority order

1. Pinned canonical repository code and executed tests.
2. Accepted frontier contracts and ADRs.
3. Authoritative engineering, manufacturer, and permitted standards sources.
4. Frozen verification fixtures.
5. Historical rooms and prose summaries.

Conflicts are logged and escalated. The convenient source never silently wins.
