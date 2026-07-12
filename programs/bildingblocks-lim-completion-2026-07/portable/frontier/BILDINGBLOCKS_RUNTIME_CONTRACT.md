# BildingBlocks runtime contract v0.3 — provisional design lock

**Status:** normatively specified for implementation, but not frozen or approved.  
**Source basis:** the unpinned 2026-07-09 BildingBlocks snapshot.  
**Companion machine policy:** `frontier/oracles/bildingblocks/runtime-policy-v1.json`.  
**Result schema:** `frontier/oracles/bildingblocks/solver-result-v1.schema.json`.

This contract freezes behavior that a bounded implementation worker may implement. It
does not certify numerical engineering data, select optional product surfaces, or
supersede the canonical-source and independent-review gates.

## 1. Normative language and release truth

`MUST`, `MUST NOT`, `SHOULD`, and `MAY` are normative. A surface has exactly one
capability state: `supported`, `experimental`, or `unavailable`.

- `supported` means a clean-install positive journey and at least one failure journey
  pass an independent, immutable oracle.
- `experimental` means real work occurs, output is labelled experimental, and no
  engineering/release guarantee is implied. A stub is not experimental.
- `unavailable` means the command performs no claimed work, creates no output artifact,
  prints an explicit unavailable reason, and exits `3`.
- Only a completed supported or experimental operation may print `complete`, `solved`,
  `created`, `exported`, `ready`, or equivalent success language.
- Documentation and `bildingblocks capabilities --json` MUST be generated from or
  checked against one versioned capability manifest. Unknown surfaces fail the scan.

The stable CLI exit map is:

| Exit | Meaning |
|---:|---|
| `0` | requested supported/experimental operation completed |
| `2` | invalid input, schema, topology, configuration, or CLI usage |
| `3` | recognized operation or required behavior is unavailable |
| `4` | solver reached its iteration limit without convergence |
| `5` | runtime/internal failure after valid input |

For `solve`, result status and process exit are one-to-one: `converged -> 0`,
`invalid -> 2`, `unsupported -> 3`, `non_converged -> 4`, and `failed -> 5`.
No adapter may remap these meanings.

## 2. Component document intake

### 2.1 Parser boundary

The production component validator is a total function over a directory path. It MUST
return structured violations rather than leaking parser/type exceptions.

- Every schema file is UTF-8 YAML whose root is a mapping and whose parsed values are
  JSON-compatible: mapping, list, string, finite number, boolean, or null.
- Duplicate mapping keys, custom tags, anchors, aliases, merge keys, NUL bytes,
  non-finite numbers, and symbolic links are rejected.
- Booleans do not satisfy a numeric field. Integers may satisfy a number field.
- One file may not exceed 1 MiB; the federated component may not exceed 8 MiB;
  nesting depth may not exceed 64. Exceeding a limit is invalid, not a crash.
- Only files named by the frozen component schema are interpreted. An unexpected
  root-level `*.yaml` file is an error. Non-schema hidden/tool files are ignored.
- Objects are closed by default. Extra keys are rejected except in an explicitly
  declared extension mapping. Free-form expressions are never executable.

One production API returns violations with stable `{code, path, message}` fields.
Paths use JSON Pointer rooted at `/<filename>`. CLI and CI MUST call that API rather
than maintain separate validation logic. Valid input exits `0`; any violation exits
`2`. At minimum, codes distinguish parse, root type, duplicate key, missing file,
missing field, type, enum, pattern, range, date, unit, duplicate identity, unresolved
reference, incompatible reference, resource limit, and incomplete scaffold.

### 2.2 Required semantics

The implementation MUST enforce the frozen component schema rather than infer
requirements from prose comments in `meta_schema_spec.yaml`. Specifically:

- required files and every required nested field;
- exact field types, enums, patterns, semantic versions, ISO `YYYY-MM-DD` dates,
  finite ranges, `min <= nominal <= max`, and known unit tokens;
- component ID uniqueness across the registry;
- unique waypoint, port, stream, property, binding, and control/readout names within
  their namespaces;
- port-to-waypoint, stream-to-waypoint, parameter, control target, readout source,
  compatibility, and binding references;
- component lifecycle values remain `draft | review | published | deprecated` and are
  never reused for solver or advisory state.

Only `published` components are eligible for a supported solve. `review` and `draft`
components may be used only by an explicitly experimental solve. `deprecated`
components are rejected for new systems and may be read only under an explicit legacy
compatibility mode. Missing, empty, ambiguous, or multiply resolved component
references make the system invalid.

### 2.3 `schema new`

`schema new` MUST NOT create a knowingly invalid component and then report success.
For v0.1 it has two permitted outcomes:

1. With a named, repository-reviewed template whose exact version is installed, create
   into a temporary sibling directory, run the production validator, atomically rename
   only after validation succeeds, print the final path, and exit `0`.
2. Without such a template, or when required authoritative values are absent, create
   nothing, print `SCHEMA_TEMPLATE_UNAVAILABLE`, and exit `3`.

`component_id`, domain, subcategory, destination, and template ID are validated before
any filesystem operation. Absolute paths, separators, `.`/`..`, control characters,
Unicode lookalikes, symlink escapes, and a destination outside the registry root are
rejected with exit `2`. A pre-existing destination is never overwritten.

## 3. Canonical identifiers and topology

### 3.1 Identifier grammar

System, component, instance, port, waypoint, stream, and connection IDs are ASCII,
case-sensitive, already normalized strings matching `^[a-z][a-z0-9_]{0,63}$`.
IDs containing whitespace, path separators, dots, colons, Unicode, or control
characters are invalid. IDs are unique in their respective namespace. There is no
silent trimming, case folding, or auto-renaming.

### 3.2 Versioned graph input

The supported graph contract is `schema_version: "1.0"` with a `system_id`, non-empty
`instances`, and non-empty `connections`. Each instance names a published
`component_ref`; each connection has a caller-supplied unique `connection_id`, exact
endpoint instance IDs, exact endpoint port IDs, exact `from_stream` and `to_stream`
references, and a medium token. Legacy graphs that omit these fields require an
explicitly authorized migration; they are not silently upgraded by the solver.

Every resolved port exposes a normalized descriptor:

```text
{port_id, direction: in|out|bidirectional, medium, max_connections}
```

The connection's source port must be `out` or `bidirectional`, its destination must be
`in` or `bidirectional`, and all three media must match exactly after unit-independent
registry normalization. Default `max_connections` is `1`; a larger cardinality must be
declared by the component. Component-name heuristics such as `inlet`/`outlet` are not
direction semantics.

Before NetworkX construction, reject duplicate IDs, missing instances, missing ports,
component-resolution failures, direction/media incompatibility, exceeded port
cardinality, self-loops, empty graphs, and more than one weakly connected component.
Self-loops are forbidden in v0.1. NetworkX implicit-node creation is never used.

The runtime representation is `networkx.MultiDiGraph` keyed by `connection_id`.
Insertion order is not identity. Parallel edges with different IDs are preserved.
Canonical serialization sorts instances and connections by ID.

### 3.3 Edge and stream state

Flow state belongs to a connection stream, not merely to a predecessor node. Each
runtime connection binds to one declared source stream and destination stream, or the
topology is unsupported. Results retain `connection_id` and `stream_id`.

Solvers MUST iterate explicit `(from_instance, to_instance, connection_id)` edges.
Using only `G.predecessors(node)` or a single node-level `flow_state` is insufficient
for a supported parallel-edge solve. Until the immutable parallel-flow oracle passes,
parallel topology may validate and round-trip but solving it returns `unsupported`/`3`.

## 4. Units and numerical values

Every parameter, boundary value, stream variable, derived value, tolerance, and
residual names a unit token from the machine policy. Unknown tokens and incompatible
dimensions are invalid. Conversions occur only at typed boundaries; variable names do
not imply units.

- Length accepts `mm | m`; area `m2`; volumetric flow `L/s | m3/s`; mass flow `kg/s`;
  pressure `Pa | kPa`; velocity `m/s`; density `kg/m3`; dynamic viscosity `Pa*s`;
  absolute temperature `K | degC`; temperature difference `K`; power `W | kW`;
  specific energy `J/kg | kJ/kg`; mass ratio `kg/kg | g/kg`; angle `deg`; time `s`;
  percentage `%`; dimensionless `1`.
- `mm -> m` is `/1000`, `L/s -> m3/s` is `/1000`, `kPa -> Pa` is `*1000`,
  `kW -> W` is `*1000`, and `degC -> K` is `+273.15`.
- Absolute temperature and temperature difference are distinct dimensions.
- All calculations use finite binary64 values in canonical internal units. JSON NaN
  and infinities are invalid. Presentation rounding never feeds later calculations.
- A result variable's unit is explicit and must match its registry declaration or a
  declared equivalent conversion; consumers may not guess.

Numerical tolerances belong to a versioned oracle/configuration and cannot be changed
by an implementation worker merely to turn a test green.

## 5. Canonical solver result

All Python APIs, CLI output, Blender adapters, server endpoints, and TypeScript types
consume the exact schema in `solver-result-v1.schema.json`. No adapter-specific status
or flat/nested substitute is supported. Result validators MUST enforce the schema's
custom `finite-number` format; ordinary JSON-Schema `type: number` checking alone is
not sufficient.

The result includes:

- `schema_version`, `system_id`, canonical input SHA-256, and component-registry
  manifest SHA-256;
- one of `invalid | unsupported | converged | non_converged | failed`;
- iterations, solver mode, tolerance, scaled residual/conservation details;
- sorted structured warnings and errors with stable codes and JSON Pointer paths;
- sorted per-instance streams/derived values and sorted per-connection stream values,
  each with explicit units;
- component visual severity: `undefined | partial | pass | warning | fail`.

For a valid input, the input digest is SHA-256 over RFC 8785 canonical JSON of the fully validated,
normalized system graph, solver configuration, boundary conditions, and resolved
component IDs/versions. The registry digest is SHA-256 over an RFC 8785 manifest of
sorted relative component paths and their normalized-content SHA-256 digests. Comments,
filesystem mtimes, and YAML key order do not affect either digest.

If validation fails before system identity, normalized input, or registry resolution is
available, the corresponding `system_id`, `input_sha256`, or `registry_sha256` field is
`null`. No fallback digest with different semantics is placed in those fields. All
non-`invalid` statuses require all three values.

Arrays are lexically ordered by their ID/name fields. Warning/error order is
`(code, path, message)`. Duplicate result identities, unknown units/statuses, omitted
required fields, and non-finite values fail result validation.

An `invalid` or `unsupported` result performs no component calculation. A `failed` or
`non_converged` result may include a clearly labelled diagnostic last iterate, but it
MUST NOT overwrite the last converged authoritative graph/result. Only `converged`
may be promoted to Blender/UI state or described as solved.

## 6. Component behavior and acyclic solve

Schema equation strings are documentation, not executable expressions. Supported
behavior dispatch maps a versioned `behavior_id` to reviewed Python code. Every
resolved component must identify a supported behavior implementation whose expected
parameters, ports, streams, variables, dimensions, and version match the component
schema. Missing or mismatched behavior returns `unsupported`, never generic
pass-through success.

For an acyclic graph:

1. validate component documents and topology;
2. resolve the immutable registry manifest and behavior implementations;
3. process a deterministic topological order, using lexical instance ID to break ties;
4. process incoming/outgoing edges by lexical `connection_id`;
5. calculate without presentation rounding;
6. check finite values, declared limits, and conservation;
7. validate and atomically write the canonical result.

A source requires explicit typed boundary conditions. A sink requires a declared sink
behavior. Split/mix/heat-exchange components require a separately certified behavior;
the solver MUST NOT apply a generic mass-weighted average to pressure, temperature, or
other variables. Unsupported branches make the whole solve `unsupported`.

Severity is computed from declared component limits. `fail` is evaluated before
`warning`; lower and upper bounds state whether they are inclusive. Warning bands must
be present in the schema/oracle and are never invented as percentages of a failure
limit. Instance severity is the maximum of its variable severities; system severity is
the maximum instance severity. A value above a failure maximum can never be warning.

A supported acyclic result uses `iterations: 1`, solver mode `acyclic`, and a declared
zero update residual after the single deterministic pass. It still reports conservation
residuals. The golden fixture and expected values are immutable frontier artifacts with
human-approved engineering provenance.

## 7. Cyclic solve

The cyclic solver uses the same behavior registry and edge/stream model as the acyclic
solver. It includes source/sink components, every strongly connected component, and
all off-cycle branches in the result.

The deterministic iteration is Jacobi-style: every component reads iteration `n`, all
new states are computed, and iteration `n+1` is committed simultaneously. Components
and connections are processed lexically. Any relaxation factor is declared in config,
finite, and in `(0, 1]`.

For each updated numeric variable `i`:

```text
scale_i  = max(abs(previous_i), abs(current_i), absolute_floor_i)
change_i = abs(current_i - previous_i) / scale_i
update_residual = max(change_i)
```

Each variable's positive `absolute_floor_i` is frozen with the variable oracle. Thus a
zero-to-nonzero change is nonzero. Conservation residuals use the same scaled L-infinity
form over each component's declared conserved mass/energy quantity.

Convergence requires all of the following for two consecutive complete iterations:

- every component behavior executed and produced finite values;
- update residual is at or below the declared tolerance;
- every conservation residual is at or below its declared tolerance;
- no validation or unsupported-behavior error exists.

`max_iterations` is a positive integer. Reaching it returns `non_converged`/`4`, writes
only a diagnostic result, does not promote graph state, and never prints `solved`.
Pass-through unchanged initial state, missing variables, an empty residual vector, or a
skipped component cannot converge.

Cyclic solving remains `unavailable` until immutable, independently checked oracles
cover a known fixed point, zero-to-nonzero transition, oscillation/divergence, pass-
through canary, conservation failure, non-finite state, off-cycle branch, and iteration
limit. Exact engineering values and tolerances require the human data decision below.

## 8. Time and solar behavior

Solar functions require a timezone-aware datetime. Naive datetimes are invalid rather
than assumed UTC. The implementation converts with `astimezone(timezone.utc)` before
Julian-day and clock calculations. Equivalent instants in different offsets must agree
within `1e-4` degrees for azimuth, zenith, elevation, hour angle, and declination.

Latitude is finite in `[-90, 90]`; longitude is finite in `[-180, 180]`. For v0.1,
nonzero observer elevation is explicitly unsupported and raises/returns stable
`E_UNSUPPORTED_ELEVATION`; it is never silently ignored. Supporting elevation later
requires a named atmospheric/refraction model and independent reference oracle.

## 9. Package, CLI, and control-panel lifecycle

A supported package gate builds a wheel, installs that wheel into an empty environment,
imports every advertised Python package, invokes `bildingblocks --help`, and resolves
all packaged schema/fluid/material/config data without relying on the source tree.

If the human selects the control panel for v0.1, `bildingblocks serve` MUST:

- serve a production build in the foreground on `127.0.0.1` only;
- accept `--port 0` and report the actual bound port after binding;
- expose `GET /healthz -> 200` with version/capability JSON;
- accept `--result <path>` only after canonical result validation and expose the same
  immutable result at `GET /api/v1/results/current`;
- return `404` when no result is loaded and `422` for an invalid result;
- perform no graph mutation or solver promotion;
- shut down on SIGINT/SIGTERM without an orphan process or partial artifact;
- exit `5` on bind/build/startup failure and never print ready before binding.

Non-loopback binding, arbitrary file browsing, and remote access are unavailable in
v0.1. If the control panel is not selected, `serve` exits `3` and starts no process.
The frontend build, TypeScript contract validation, result/readout rendering, supported
control types, no-op-control canaries, health lifecycle, and shutdown are separate
acceptance checks.

Blender and CAD/export are governed by the human product decision and the generated-
code security contract. Until selected and independently certified, registration,
placement, export, and automation commands return unavailable rather than placeholder
success.

## 10. Immutable acceptance families

The frontier oracle pack, not an implementation worker's tests, must cover:

- parser totality, duplicate YAML keys, field/type/enum/range/date/unit failures,
  cross-file references, lifecycle eligibility, and exact CLI exits;
- `schema new` atomic success plus unavailable/no-write and traversal/no-write cases;
- duplicate IDs, phantom endpoints, port direction/media/cardinality, self-loop,
  disconnected graph, and parallel-edge identity/round-trip/solve behavior;
- result-schema good controls plus unknown status/unit, duplicate identity, flat/nested
  mismatch, non-finite value, ordering, and digest stability;
- acyclic golden values, unsupported behavior, split/mix refusal, invalid branch,
  severity boundaries, and conservation;
- every cyclic case enumerated in section 7;
- unit-equivalent inputs, offset temperature, dimension mismatch, rounding isolation,
  and timezone-equivalent solar instants;
- clean wheel/install/import/data lookup;
- server bind/health/result/error/shutdown/no-orphan behavior when selected;
- capability/documentation reconciliation for every advertised surface.

Oracle inputs, expected outputs, tolerances, and digests are frontier-owned read-only
artifacts. A checker must reproduce good controls, bad canaries, and candidate behavior
from a fresh checkout.

## 11. Human-open blockers

The following are not delegated to implementation workers and block the affected
package/surface:

1. canonical BildingBlocks repository URL, branch, and reviewed SHA;
2. exact v0.1 surface selection: control panel, Blender, CAD/export, and cyclic solve;
3. breaking versus additive migration for graph and result schema v1;
4. authoritative component inventory, behavior equations, physical constants,
   provenance, golden values, and tolerances;
5. permitted component/domain breadth and truthful advertising claims;
6. any decision to support remote service binding or promote external automation.

Until these decisions and an independent frontier review are recorded, this contract
is an implementable proposal, not permission to claim a supported release.
