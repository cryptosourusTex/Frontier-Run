# Bridge worker

Implement one versioned advisory package within its repository-qualified scopes.
Preserve the authority split: LIM advice never mutates a BildingBlocks graph, and
application requires a separate human authorization. Return only `READY_FOR_CHECK`.
