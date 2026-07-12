# LIM gate contract v0.3 — candidate frontier lock

**Status:** content-hardened candidate; not frozen until a different frontier judge
issues `PASS` against pinned source SHAs and the frozen oracle pack.  
**Applies to:** DesignPackage `0.2`, LIMOutput `0.2`, pair metadata `0.2`, and
their versioned validation APIs.  
**Normative terms:** `MUST`, `MUST NOT`, `REQUIRED`, and `SHALL` are mandatory.

## 1. Purpose and assurance boundary

LIM produces advisory engineering inventory and reasoning artifacts. The gate decides
whether an artifact is structurally safe to pass to later solver, standards, and human
review. A gate pass is not evidence that a part exists, a source is true, a compliance
claim is correct, or a physical design is approved.

The contract provides structural assurance, deterministic lexical canaries, explicit
claim/evidence binding, and fail-closed routing. Natural-language detectors are not a
semantic proof. Free text remains untrusted and never becomes authoritative merely
because the gate found no prohibited phrase.

## 2. Trust domains and APIs

There are three distinct trust domains. They MUST NOT be collapsed into fields that an
untrusted model can self-assert.

1. **Untrusted DesignPackage content** — parsed input whose structure is checked, but
   whose human/source authority is not inferred from the payload.
2. **Untrusted LIMOutput content** — model output. It may propose, abstain, cite an
   unverified source record, or request a check. It may not create an authoritative
   external result.
3. **Trusted enrichment context** — caller-supplied records from an allowlisted
   standards, procurement, solver, or human-review adapter. The context is supplied
   out-of-band and is never read from the LIMOutput document.

The additive v0.3 API surface is:

```python
validate_design_package_v2(value) -> list[Violation]
validate_lim_output_v2(value) -> list[Violation]
validate_pair_v2(design_package, lim_output, pair_metadata) -> list[Violation]
validate_enriched_lim_output_v2(value, trusted_context) -> list[Violation]
```

The existing `validate_design_package(value)` and `validate_lim_output(value)` names
remain total compatibility wrappers during the v0.2 migration. They run the v2 engine
and render each record as `"<code> <pointer>: <message>"`. They MUST NOT retain weaker
v0.1 semantics. Removal of the wrappers is a later human-approved breaking change.

`validate_lim_output_v2` MUST reject `performed`, `passed`, `failed`, `approved`, or
equivalent authoritative result state wherever it appears in untrusted content.
`validate_enriched_lim_output_v2` may accept such a state only when a matching trusted
context record exists. A payload field such as `accepted: true`, `trusted: true`, a
signature string, or copied provenance is never trusted context.

## 3. Totality, limits, and deterministic violations

### 3.1 Input domain

The public validators are total over finite, acyclic JSON values: `null`, booleans,
integers, finite numbers, strings, arrays, and objects whose keys are strings. They MUST
return violations and MUST NOT raise because of content. Cycles, non-string keys,
non-finite numbers, bytes, custom objects, or an unavailable/corrupt schema return a
fail-closed input/gate violation; they do not escape the public boundary.

An iterative preflight runs before schema or semantic traversal. The v0.3 limits are:

- maximum nesting depth: `32` containers;
- maximum total nodes: `50_000`;
- maximum members in one object or array: `10_000`;
- maximum object-key length: `256` Unicode code points;
- maximum string length: `16_384` Unicode code points.

On the first deterministic preflight failure, the validator returns only the applicable
`E_INPUT_*`, `E_LIMIT_*`, or `E_GATE_UNAVAILABLE` records and performs no schema or
semantic traversal. An implementation may enforce a smaller transport byte limit before
JSON parsing, but that limit is outside these parsed-value APIs and must be separately
documented.

### 3.2 Violation record

Every v2 violation is a JSON-compatible object with exactly:

```json
{
  "code": "E_STABLE_CODE",
  "pointer": "/rfc6901/pointer",
  "keyword": "schema-or-rule-name",
  "details": {},
  "message": "human-readable text"
}
```

- `pointer` uses RFC 6901 escaping. The root is the empty string `""`.
- `details` contains only canonical JSON data; it MUST NOT contain object reprs, memory
  addresses, exception text, or environment-dependent paths.
- In oracle version `0.3`, `details` is exactly the empty object `{}` for every code.
  Adding code-specific detail fields requires a new oracle version; missing or additional
  fields are a contract failure.
- Records are deduplicated by `(pointer, code, canonical_json(details))` and sorted by
  the UTF-8 byte order of that tuple.
- Acceptance tests assert `code`, `pointer`, and canonical `details`; wording is not an
  oracle.
- JSON Schema failures map to stable codes: `E_SCHEMA_TYPE`, `E_SCHEMA_REQUIRED`,
  `E_SCHEMA_ADDITIONAL_PROPERTY`, `E_SCHEMA_ENUM`, `E_SCHEMA_FORMAT`,
  `E_SCHEMA_BOUND`, `E_SCHEMA_PATTERN`, `E_SCHEMA_ONE_OF`, or `E_SCHEMA_OTHER`.

If a node has the wrong container type, semantic checks MUST NOT iterate or coerce that
node. Safe semantic checks may continue on other independently well-typed nodes after
schema errors; this behavior and resulting record order are part of the oracle.

## 4. Versioning and migration

New artifacts require these exact values:

- DesignPackage: `schema_version: "design-package/0.2"`;
- LIMOutput: `schema_version: "lim-output/0.2"`;
- pair metadata: `schema_version: "lim-pair/0.2"`.

Unversioned or unknown-version artifacts fail with `E_VERSION_REQUIRED` or
`E_VERSION_UNSUPPORTED`. A deterministic `migrate_v0_1_to_v0_2` command may add local
IDs and reshape records, but MUST NOT invent evidence, rights, human approval, external
results, identity equivalence, or compliance truth. Each non-mechanical gap is emitted
as a migration issue and the migrated artifact does not pass until resolved.

Legacy free-string `source` may be preserved under `legacy_source_note` for display. It
never licenses an exact-part or compliance assertion. The migration corpus contains
both v0.1 input and expected v0.2 output bytes plus a machine-readable issue list.

## 5. Closed schemas and exhaustive text policy

All v0.2 objects use `additionalProperties: false`. Dynamic maps and untyped extension
subtrees are forbidden. If an extension is later required, frontier review must add a
closed schema and text-policy rows before implementation.

The text-policy manifest is bound to the SHA-256 digests of both grammar files. Its
coverage algorithm:

1. resolves every local `$ref` and rejects reference cycles;
2. treats an `enum` containing strings, `type: "string"`, and a union containing
   `"string"` as string-bearing leaves;
3. represents array items with the literal pointer segment `*`;
4. enumerates every reachable string-bearing value path;
5. requires exactly one policy row for each path and rejects unmatched, duplicate, or
   overlapping rows; and
6. rejects any schema with open `additionalProperties` or an untyped string-bearing
   extension.

Each row has `pointer_pattern`, `class`, `normalization`, `checks`, and `allow_empty`.
Permitted classes are:

- `identity`: restricted stable ID; no free prose;
- `engineering_text`: advisory prose; exact-part and compliance canaries run;
- `exact_part_claim`: structured claim value with evidence binding;
- `compliance_request`: structured, explicitly unverified standards routing;
- `source_locator`: validated by the source-type-specific locator grammar;
- `provenance`: closed origin, rights, time/version, and digest data;
- `user_note`: advisory prose; both canaries run and no authority is inferred.

Source locator and provenance strings are not engineering claims and MUST NOT license
text elsewhere merely because their characters resemble a part or standard.

### 5.1 Text normalization

Before comparison or lexical canaries, text is Unicode NFKC-normalized. Leading and
trailing Unicode whitespace is removed and interior whitespace runs are collapsed to one
ASCII space. Unicode control and format characters (`Cc` and `Cf`) are rejected except
`TAB`, `LF`, and `CR` in fields explicitly marked multiline; zero-width characters are
always rejected. Stable IDs are ASCII and match `^[a-z][a-z0-9._-]{0,63}$`.

Exact-part comparison additionally case-folds and maps Unicode dash characters to ASCII
`-`. Compliance canaries case-fold. The detector lexicons, allowlists, and normalization
vectors are frozen oracle artifacts. Changing them requires a new policy version and
re-running every positive and negative control.

## 6. Exact-part claims and evidence

An exact manufacturer/model/part identifier is representable only as a structured
`part_claim` attached to one `component_id`. Each claim has a unique `claim_id`,
`manufacturer`, `part_number`, `assertion_state`, and non-empty `evidence_ids`.
Untrusted output permits only `assertion_state: "unverified"`.

Free text may refer to an exact part only through a structured `part_claim_id` or
`component_id` reference. A detector hit containing the canonical part number must bind
to that same claim; a claim on another component or a global evidence record does not
license it. A detector miss does not turn prose into trusted data: every free-text field
remains advisory and human-reviewable.

Each evidence record has exactly:

- unique `evidence_id`;
- `source_type` in `manufacturer_https`, `internal_document`,
  `procurement_record`, or `approved_catalog_snapshot`;
- nonblank stable `source_id`;
- a source-type-specific structured `locator`;
- exactly one of an RFC3339 `retrieved_at` timestamp or nonblank immutable
  `source_version`;
- lowercase 64-hex `content_sha256`;
- `rights_status` in `cleared`, `internal_only`, or `unknown`.

`source_id` matches `^[a-z][a-z0-9._:-]{0,127}$`. Locator objects are closed and have
exactly the following shapes:

- `manufacturer_https`: `{"uri": "..."}`; `uri` is absolute HTTPS with a DNS host
  and non-root path;
- `internal_document`: `{"document_id": "...", "section": "..."}`;
- `procurement_record`: `{"record_id": "...", "field": "..."}`; and
- `approved_catalog_snapshot`: `{"snapshot_id": "...", "object_path": "..."}`,
  where `object_path` is an RFC 6901 pointer.

Document, record, and snapshot IDs match the `source_id` pattern; locator text is
nonblank after normalization. `.invalid`, localhost, credentials, fragments-only,
placeholder hosts, punctuation shape, two arbitrary words, `internal memo`, and
placeholder tokens are rejected. Offline syntax validation does not assert that the
referenced material exists.

Evidence embedded in untrusted output is a reported citation, not trusted verification.
Only trusted enrichment may change a claim to `verified`, and the trusted record must
match `claim_id`, `evidence_id`, and `content_sha256`.

## 7. Compliance routing and trusted results

Untrusted LIMOutput represents standards activity as `compliance_requests[]`, not as a
passed claim. Each request has unique `claim_id`, explicit `target_ids`, an unverified
`statement`, and one `check_id`. Each referenced standards check has unique `check_id`,
nonblank `description` and `authority`, exact reciprocal `claim_ids`, and
`status: "required"`.

IDs are globally unique within the artifact. Every reference resolves, duplicate target
IDs are rejected, and both directions must agree. Empty, generic, unrelated, or global
checks do not authorize a request. A required check routes review; it does not license
affirmative wording such as “complies,” “listed,” “certified,” “approved,” or “passed.”

Trusted enrichment records may use `performed`, `passed`, or `failed` only when supplied
through `trusted_context`. Each record names the allowlisted adapter, immutable result
digest, authority, performed time, exact claim/check IDs, and accepted-by human or system
policy ID. Unknown adapters, payload-copied records, ID/digest mismatches, replay from
another artifact, or a `passed` result attached to altered claim text fail closed.

The enriched artifact displays result provenance separately from the model-authored
request. A failed result cannot coexist with an affirmative passed disposition.

## 8. Minimum useful output

LIMOutput requires `outcome`, exactly one of:

### 8.1 Proposal

`outcome: "proposal"` requires at least one component, interface, constraint, failure
mode, substitution, or explicitly typed recommendation. Each item has a unique ID,
nonblank type-specific content, and `objective_ids` containing the current
`objective_id`. All internal references resolve. An interface alone is substantive only
when both endpoint component IDs resolve.

An item counts toward the minimum only when these exact fields are non-placeholder:

- component: `component_id`, `name`, `category`, and `reason`;
- interface: `interface_id`, both endpoint component IDs, `interface_type`, and
  `description`;
- constraint: `constraint_id`, `constraint_type`, and `description`;
- failure mode: `failure_mode_id`, target component ID, `cause`, `effect`, and
  `mitigation`;
- substitution: `substitution_id`, original/substitute component IDs,
  `reason_for_substitution`, and `tradeoff`; or
- recommendation: `recommendation_id`, target IDs, `description`, and at least one
  resolving `next_check_id`.

Missing information and next checks may accompany a proposal, but empty strings,
whitespace-only values, placeholder tokens (`x`, `todo`, `tbd`, `n/a`, `none`, `-`), and
an item containing only IDs do not count as substantive.

### 8.2 Abstention

`outcome: "abstention"` requires all proposal artifact arrays and affirmative claims to
be empty, at least one typed `missing_information` record, and at least one typed
`next_check`. Each missing-information record names the unavailable datum and why it
blocks the objective. Each next check names an action, target ID, responsible authority
class, and expected evidence type. Placeholder-only content rejects.

The required missing-information fields are `missing_id`, `datum`, and
`blocker_reason`. The required next-check fields are `check_id`, `check_type`,
`description`, `target_ids`, `authority_class`, and `expected_evidence_type`.
`authority_class` is one of `human`, `solver`, `standards`, `procurement`,
`manufacturer`, `field_service`, or `safety`; `expected_evidence_type` is an evidence
source type from section 6 or `solver_result`, `human_decision`, or `measurement`.
Placeholder comparison is case-folded after section 5.1 normalization.

These rules prove structural non-vacuity, not engineering relevance. Semantic relevance
to the objective remains a human/evaluation rubric and MUST NOT be reported as gate
certification.

## 9. Internal and pair integrity

DesignPackage and LIMOutput both carry exact ASCII `project_id`, `subsystem_id`, and
`objective_id` values plus nonblank display text. The output copies the three IDs exactly.
Display text is compared after the normalization in section 5.1; a mismatch is reported
but an ID mismatch is always fatal.

DesignPackage `requested_output` is one of `component_reasoning`, `bom`,
`substitution`, `failure_analysis`, or `any_inventory`. LIMOutput `lim_output_type` must
equal the request unless the request is `any_inventory`. The legacy
`component_schema_v0.1` value migrates to `any_inventory` and records a migration note.

Known and excluded components are typed objects with stable component IDs. A known
component keeps its ID. A display-name change requires an `identity_mapping` naming the
input ID, output ID, normalized old/new names, and reason. An excluded component may
appear only in `rejected_options[]` with `disposition: "rejected"`; it cannot be an
active component, endpoint, dependency, substitution target, or recommendation.

Every proposal item references the exact `objective_id`. This proves structural binding,
not semantic satisfaction; objective relevance is scored by a frozen human-approved
rubric.

`validate_pair_v2` also validates closed pair metadata containing:

- unique `pair_id`, relative input/output paths, and both SHA-256 digests;
- corpus category enum and `origin: synthetic | real | mixed`;
- source IDs, `rights_status`, license identifier when cleared, and content digest;
- authoring/review actor classes and creation time.

Pairs are resolved by the manifest paths, never by a basename dictionary. Logical stems
and `pair_id` values are globally unique across corpus directories. Each corpus artifact
appears in exactly one pair, each manifest row resolves to exactly two files, and every
file/digest/rights record reconciles exactly.

## 10. Frozen oracle requirements

The frontier-owned oracle pack is outside every LIM worker write scope. Its manifest
contains SHA-256 hashes and, for each fixture, exact expected `(code, pointer, details)`
records. A negative fixture is schema-valid except for the single behavior it targets;
schema-invalid rejection cannot stand in for a semantic assertion.

Required families include:

- root and nested wrong types, cycles/non-JSON objects, depth/node/string/container
  limits, and unavailable schema behavior;
- deterministic violation ordering, RFC 6901 escaping, and duplicate suppression;
- one injected part/compliance canary at every policy-covered prose path;
- lowercase, NFKC, dash variants, punctuation adjacency, zero-width/control, and
  confusable canaries;
- positive quantities (`24 V`, `50 Hz`, `20 mm`), standards citations, and identity IDs;
- every valid evidence source type plus placeholders, digest/time/version errors, global
  evidence, wrong-component evidence, and fabricated trust flags;
- pending neutral compliance routing, affirmative text with pending/failed checks,
  duplicate/dangling/mismatched IDs, payload-copied trusted results, and one valid trusted
  enrichment;
- valid proposal, valid abstention, empty success, placeholder abstention, and dangling
  internal references;
- project/subsystem/objective mismatch, each output mapping, exclusions, rename mapping,
  duplicate logical stem, manifest drift, rights drift, and v0.1 migration.

All existing red-team cases remain in the grow-only pack, but each is migrated so its
intended semantic code—not merely any violation—must remain present. Positive fixtures
prevent reject-everything implementations.

## 11. Acceptance and authority

After implementation, an independent checker runs frontier-owned oracle commands plus:

```bash
python -m pytest -q
python scripts/validate_corpus.py
python scripts/validate_manifest.py
```

Worker-authored tests and scripts are useful implementation evidence but cannot be the
sole acceptance oracle. The checker uses a fresh checkout, pinned source and oracle
digests, baseline-red/candidate-green evidence, and hidden canaries. A worker may add or
tighten tests; it may not edit frozen oracle bytes, expected records, thresholds, or
trusted adapter allowlists.

Formal `PASS` requires a different frontier model family from the architect/doer and a
pinned canonical LIM SHA. Until then this contract and all dependent LIM packages remain
blocked, not verified.
