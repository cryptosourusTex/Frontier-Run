# Org chart

| Role | Tier | Job | May | Must not | Checked by |
|---|---|---|---|---|---|
| Frontier architect | Frontier | Freeze contracts, oracles, and worker seams | Read both repos; write frontier artifacts; perform exact-scope `R-00` source revalidation | Implement target code, self-certify, merge | Frontier judge + human |
| Frontier judge | Different frontier instance/family | Attack contracts and critical candidates | Execute adversarial, source-revalidation, and terminal gates | Author or repair reviewed work | Human owner |
| Router | Deterministic controller or mid-tier | Release the next dependency-ready packet | Read registry, receipts, queues | Reinterpret contracts or skip a red gate | Program lint |
| LIM worker | Auditioned lower tier | Implement one LIM packet | Modify assigned repository-qualified scopes; add regressions | Change frozen oracle; train without approval | LIM checker |
| BildingBlocks worker | Auditioned lower tier | Implement one application packet | Modify assigned repository-qualified scopes; add regressions | Invent engineering data; alter frozen contract | BB checker |
| Bridge worker | Auditioned lower tier | Implement the advisory-only seam | Modify only assigned LIM, BildingBlocks, and integration scopes | Apply an advisory or broaden authority | Frontier judge |
| Independent checker | Separate actor | Reproduce evidence from a fresh checkout | Run checks; issue PASS/FAIL/ABSTAIN | Fix the candidate in the same role | Frontier judge on disputes |
| Security checker | Separate security-qualified actor/family | Attack generated-code, path, secret, and correction boundaries | Run hostile protected oracles | Repair the candidate or approve execution | Frontier judge + human |
| Harvester | Mid-tier or human | Reconcile histories, receipts, bloat, secrets | Prepare PR/harvest report | Merge, tag, release, flatten history | Human owner |
| Publisher | Protected release actor | Perform one exact human-authorized branch push | Push the bound URL/branch/commit only | Merge, release, deploy, change visibility, or broaden authorization | Human owner |
| Human owner | Human | Product, legal, spend, publication, release | Ratify reserved decisions | Delegate responsibility for final approval | N/A |

## Separation rule

A worker may report only `READY_FOR_CHECK`. Only an independent checker may report
`PASS`, `FAIL`, or `ABSTAIN`. Critical security, validation-oracle, or solver work
requires a different frontier model family as checker; otherwise it stays blocked.
