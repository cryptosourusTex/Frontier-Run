# LIM → BildingBlocks advisory bridge contract v0.2 — provisional

**Contract owner:** `F-04`  
**State:** revised after independent FAIL; not frozen until canonical source pins and a
new independent PASS review exist.  
**Normative schemas:** `frontier/schemas/design-package-v0.2.schema.json`,
`frontier/schemas/advisory-record-v0.2.schema.json`, and
`frontier/schemas/advisory-authorization-v0.2.schema.json`.

## 1. Authority boundary

LIM is advisory. BildingBlocks alone owns component identity, schemas, ports,
topology, units, solver truth, graph mutation, and lifecycle state. Validation of a
LIM response does not authorize a graph edit. Registry resolution does not authorize
a graph edit. A human authorization is a separate, exact, single-use capability.

The bridge has two different operations:

1. `assemble_advisory(design_package, gated_lim_output, trusted_context)` is pure and
   returns an `AdvisoryRecord` or typed violations.
2. `apply_authorized_advisory(graph, advisory, authorization)` belongs to a separate
   human-controlled package and is outside LIM. It revalidates all bindings
   immediately before one atomic change.

No API combines these operations.

## 2. Canonical bytes and identity bindings

Every structured digest is SHA-256 over UTF-8 JSON Canonicalization Scheme bytes
(RFC 8785). Digests are 64 lowercase hexadecimal characters. Binary artifacts are
hashed over their exact bytes. An advisory binds all of:

- `request_id` and a fresh 256-bit hexadecimal `nonce`;
- exact `design_package_sha256` and gated `lim_output_sha256`;
- LIM schema version, gate version, and text-policy digest;
- BildingBlocks registry version and registry digest;
- authoritative graph-input digest and solver-result contract version;
- bridge contract version.

Mismatch, omitted binding, stale registry/graph digest, version downgrade, reused
nonce, or reused consumed authorization returns a typed rejection. Nothing is
partially resolved or applied.

## 3. DesignPackage

The producer reads one pinned BildingBlocks snapshot and emits the closed schema in
`design-package-v0.2.schema.json`. It contains stable project/subsystem/objective IDs,
known and excluded component IDs, constraints, environment, requested output class,
registry identity, and graph identity. Free-form model output never supplies these
authoritative identifiers.

Known and excluded IDs are disjoint. All component IDs must exist in the pinned
registry. Constraints use typed values and explicit units; prose is context only and
does not become an executable parameter.

## 4. AdvisoryRecord

Only an output that passes the untrusted LIM-output gate and, where applicable, a
caller-controlled trusted-evidence enrichment step may enter the assembler. The
closed advisory schema keeps these statuses separate:

- `epistemic_status`: what is known about the recommendation;
- `resolution_status`: registry identity resolution;
- `approval_status`: always `pending` when assembled;
- `solver_status`: absent until a later BildingBlocks validation run;
- `schema_lifecycle_status`: registry metadata, never an approval.

Every recommendation has its own ID and either exactly one resolved registry
component ID or an unresolved/ambiguous candidate list. Evidence, checks, units,
ports, and tradeoffs bind to that recommendation ID. Compliance assertions remain
neutral checks unless trusted external evidence was supplied outside model output.

Unknown, excluded, ambiguous, unit-incompatible, stale, or unsupported items remain
advisory and cannot create a node, edge, parameter, file, or job.

## 5. Side-effect-free oracle

`assemble_advisory` runs in a fresh process with:

- network and credentials disabled;
- source, registry, graph, and oracle pack mounted read-only;
- a fresh empty writable temporary directory that is discarded;
- clocks and randomness injected from the frozen case;
- no access to correction stores, queues, caches, user configuration, or automation.

The checker compares canonical graph bytes and a manifest of all accessible files
before and after the call, asserts that no process/job/queue event was created, and
runs the same case twice for byte-identical output. Hashing only the graph is
insufficient because mutate-then-revert and side-channel writes are forbidden.

Negative cases include malformed LIM output, fabricated trusted evidence, invented
or excluded parts, unresolved identity, unit mismatch, registry drift, graph drift,
nonce replay, cross-project substitution, downgrade, and failed/non-converged solver
state. Every case must return the exact frozen violation code and JSON pointer.

## 6. Human authorization and TOCTOU control

`AdvisoryAuthorization` is issued by a protected human actor after viewing the exact
advisory and graph. It binds actor ID, advisory digest, graph digest, registry digest,
allowed single operation, issued/expiry times, and a unique authorization ID. It is
single-use and recorded in an append-only protected store.

Immediately before application, BildingBlocks rechecks authorization signature,
expiry, non-consumption, graph/registry/advisory digests, component lifecycle,
topology, ports, units, and parameter constraints. A successful application is
atomic and records the resulting graph digest. Any mismatch consumes nothing and
changes nothing.

## 7. Corrections and training data

Advisory rejection/correction capture is disabled by default. It may be enabled only
after the human approves a machine-readable privacy, rights, retention, provenance,
and redaction policy. Approval of an advisory never implies approval to train on its
data. Captured corrections enter quarantine and require a separate promotion
receipt.

## 8. Release rule

`F-04` may pass only when the schemas and adversarial oracle pack are content-hashed,
the bridge checks run from a controlled clean checkout, and a different frontier
judge issues a source-and-contract-bound PASS. Until then `X-01`, `X-02`, and any
application package remain blocked.
