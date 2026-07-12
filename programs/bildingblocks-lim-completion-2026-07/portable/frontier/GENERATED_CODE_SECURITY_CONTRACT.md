# Generated-code security contract v0.2 — provisional design lock

**Status:** normatively specified for implementation, but not frozen or approved.  
**Source basis:** the unpinned 2026-07-09 BildingBlocks snapshot.  
**Companion oracle:** `frontier/oracles/bildingblocks/generated-code-policy-v1.json`.

This contract covers component schemas, LLM-derived data, iLogic/VB.NET generation,
Inventor/CAD and Blender automation, filesystem paths, checksums, secrets, and execution
authorization. It never authorizes external automation to run.

## 1. Trust classes

Inputs have these fixed trust classes:

| Input | Trust |
|---|---|
| reviewed Python generator and bundled template manifest at a pinned commit | reviewed executable source |
| component YAML, including bundled or downloaded components | untrusted data |
| LLM/voice/bridge/user values | untrusted data |
| template/model/document/output paths | untrusted path data |
| checksums supplied by a component | untrusted integrity claims until verified |
| generated source and CAD artifacts | untrusted artifacts until independently inspected and authorized |

A checksum does not promote data into reviewed executable source. Repository presence
alone does not make a raw schema `code_template`, transform expression, macro, or script
trusted. Trust promotion requires a human-reviewed source change at a pinned commit and
an independent security receipt.

## 2. Template and binding model

For v0.1, executable template text MUST live in reviewed package source and be selected
by an exact `template_id` and version from a hash-pinned manifest. Component YAML may
reference that ID; it may not supply executable text. Existing schema fields such as
`ilogic_rules[].code_template` are treated as inert documentation and MUST be rejected
if any caller attempts to execute or interpolate them.

Every parameter binding is validated before generation:

- `schema_param` exists exactly once in the validated component parameter catalog;
- `inventor_param` exists exactly once in the trusted target-template manifest;
- source and target types and dimensions are compatible;
- transform is an allowlisted enum such as `identity`, `mm_to_cm`, or `deg_to_rad`, not
  source text or an expression;
- duplicate bindings and names that collide under ASCII case-folding are rejected;
- absent parameters do not silently default to `0`.

The generator accepts a typed binding object, not an arbitrary mapping. Unknown fields,
unresolved bindings, missing values, incompatible units, and unsupported types fail
closed before any source or output file is produced.

## 3. Identifier policy

Component/schema/template IDs match `^[a-z][a-z0-9_]{0,63}$`. Schema parameter and
Inventor parameter names match `^[A-Za-z][A-Za-z0-9_]{0,63}$`. All identifiers are
ASCII and must already be normalized; Unicode, whitespace, dots, path separators,
quotes, controls, comments, brackets, and punctuation are rejected. Matching is exact
and case-sensitive, while duplicate/collision checks also compare ASCII case-folded
forms because target applications may be case-insensitive.

An identifier is validated both against this grammar and against its declared manifest
binding. Grammar alone never authorizes an arbitrary Inventor parameter or template.
Untrusted text is never copied into generated comments, rule names, filenames, log
messages, or error strings without structured escaping/redaction.

## 4. Typed value serialization

Prefer the Inventor API for setting typed values. Generated VB.NET in v0.1 may contain
only these data literals:

- finite integer/number: encoded by the reviewed numeric encoder using invariant ASCII
  matching `^-?(0|[1-9][0-9]*)(\\.[0-9]+)?([Ee][+-]?[0-9]+)?$`, at most 64 characters,
  and exponent magnitude at most 308;
- boolean: exactly `True` or `False`.

Strings and enums are set through a typed API or an exact trusted manifest lookup; raw
untrusted strings are not emitted as VB literals in v0.1. Null, bytes, mappings, lists,
objects, complex numbers, Decimal values outside the accepted range, NaN, positive or
negative infinity, and values outside declared engineering ranges are rejected.
Booleans are checked before numbers so Python `bool` cannot be encoded as `0`/`1` by
numeric fall-through.

The encoder output is a deterministic function of typed input and is never reparsed as
a template. Locale, host timezone, dictionary order, and display rounding cannot alter
the bytes. Quotes, CR/LF, tabs, NUL/control characters, backslashes, Unicode
confusables, comment tokens, `End Sub`, `End If`, assignment fragments, method calls,
and document-save payloads cannot reach an executable position.

Generated source is UTF-8 with LF endings and contains a reviewed fixed header with
generator version, component manifest digest, trusted template digest, and artifact
digest sidecar. Untrusted values are not included in the header.

## 5. Filesystem containment

All schema, template, generated-artifact, state-export, and target-document paths pass
one tested containment function before access.

- Reject absolute paths, empty segments, `.` or `..`, `/` and `\\`, drive/UNC prefixes,
  NUL/control characters, Unicode separator/confusable forms, and unsupported suffixes.
- Each operation has an exact manifest suffix allowlist; v0.1 template/document/source
  suffixes are `.ipt`, `.iam`, `.idw`, `.vb`, and `.json`. A caller cannot select a
  suffix outside the operation's narrower list merely because it appears here.
- Resolve the existing parent and require it to remain beneath the configured root.
- Reject symlinks for input manifests/templates and for the final output component.
- Open outputs with exclusive/no-follow semantics, write a temporary sibling, fsync,
  and atomically rename. Never overwrite a target by default.
- Validate after normalization and again immediately before open/rename to limit TOCTOU.
- A manifest maps validated IDs to exact relative paths; callers never derive a trusted
  template path from free text alone.

These rules apply to `schema new`, `TemplateManager`, generated iLogic files,
`StatePusher` instance filenames, Blender/CAD exports, and authorization target
documents. Path rejection creates no file and does not expose the resolved host path in
ordinary logs.

## 6. Generation/execution separation

Generation is pure with respect to external automation: it returns deterministic bytes
and metadata or writes only into the approved artifact root. It MUST NOT import or call
COM, `bpy`, subprocesses, shell commands, macro runners, document methods, save/update
methods, or network services. Unit/CI/checker tests inspect bytes and metadata only.

Generated automation execution is a separate product surface and remains
`unavailable` unless the human explicitly selects it and all platform gates pass. No
worker, checker, CI job, LLM, bridge, server request, file watcher, Blender handler, or
fallback path may execute generated code.

If execution is later selected, a local human action must create a single-use
authorization record containing:

```text
schema_version, action, artifact_sha256, target_document_id,
target_document_sha256, trusted_template_sha256, issued_at_utc,
expires_at_utc, nonce, approver_id
```

Immediately before execution, the runner rehashes exact artifact and target bytes,
checks action/template/document identity, rejects expiry/reuse, and records outcome.
Any mismatch fails closed. Authorization is not called a signature and cannot be
created by an LLM or remote request. Private keys and unattended execution are outside
v0.1.

## 7. Platform boundary

Inventor execution is unsupported except on a human-approved Windows/Inventor version
pair tested in an isolated, disposable document. On macOS, Linux, missing Inventor,
unknown versions, or connection failure, the command exits `3`, creates no export, and
does not print success. Unit tests never install, connect to, or drive Inventor.

Blender script execution, Python `eval`/`exec`, dynamic imports from schema paths, and
automatic handler registration are likewise unavailable until a separate reviewed
template/permission model and platform oracle exist. Blender-independent geometry/data
generation may be supported only when it satisfies the same fixed-template, path, and
no-execution rules.

## 8. Component checksum semantics

For v0.1, integrity is checksum-based; cryptographic signing is unavailable. Product
text MUST say `checksum`, never `signature`, `signed`, or `verified author`.

The normalized checksum procedure is:

1. parse every federated YAML file with the production strict parser;
2. omit only the checksum value field itself;
3. encode each parsed document as RFC 8785 canonical JSON;
4. compute SHA-256 for each document;
5. create an RFC 8785 manifest sorted by POSIX relative path with `{path, sha256}`;
6. SHA-256 the canonical manifest to obtain the component digest.

Raw YAML comments, key order, line endings, and filesystem metadata do not affect the
normalized digest. Symlinks, duplicate paths, missing/extra schema files, unknown
algorithms, malformed digests, or a mismatch fail before registry use.

`published` components require a verified SHA-256 manifest for supported CAD/code
generation. Draft/review components may be inspected as explicitly unverified data but
cannot reach generation/execution. If checksum verification is not implemented, the
integrity and CAD/code-generation capabilities are unavailable and security claims are
removed. Signing requires a separate human-approved trust root, key custody, revocation,
identity policy, and contract revision.

## 9. Secrets and logs

Secrets are supplied only through documented local secret mechanisms, never committed
component/config/template files. Logs and exception strings MUST NOT contain API keys,
authorization records, generated source containing user values, full private paths,
document contents, environment dumps, or HTTP authorization headers.

Structured redaction runs before logging. Tests plant canaries matching common key and
token shapes plus authorization nonces and assert they are absent from stdout, stderr,
logs, receipts, and generated metadata. A substring assertion against one config file
is not a secret scan. Security receipts record only digests and redacted identifiers.

## 10. Immutable hostile oracle

The companion oracle is frontier-owned and read-only to implementation workers. It
contains good controls and bad canaries for:

- quotes, CR/LF, tabs, NUL/control bytes, backslashes, comments, and code terminators;
- `End Sub`, `End If`, assignment, method-call, shell, and document-save payloads;
- Unicode confusables and case-fold collisions;
- absolute, traversal, separator, symlink, drive, UNC, and suffix path attacks;
- missing/duplicate/unknown bindings and raw transform expressions;
- booleans versus numbers, huge values, NaN/Inf, strings/enums, and containers;
- raw schema code templates and LLM-derived template/identifier attempts;
- tampered/missing/extra checksum inputs and misleading signing claims;
- generation-to-COM/Blender/subprocess/network call paths;
- expired, reused, mismatched, or remotely supplied authorization records;
- secret canaries across configuration, errors, logs, receipts, and metadata.

Each hostile case specifies the trust class, entry point, expected stable error code,
expected exit, and a `no artifact/no external call` assertion. The checker runs the
oracle in a fresh checkout, independently scans the call graph for automatic execution,
and never executes external automation.

## 11. Required error families

Stable error families include `E_IDENTIFIER`, `E_BINDING`, `E_TYPE`, `E_RANGE`,
`E_TEMPLATE_TRUST`, `E_LITERAL`, `E_PATH`, `E_PATH_ESCAPE`, `E_INTEGRITY`,
`E_INTEGRITY_REQUIRED`, `E_PLATFORM_UNSUPPORTED`, `E_EXECUTION_UNAUTHORIZED`,
`E_AUTH_MISMATCH`, `E_AUTH_EXPIRED`, `E_AUTH_REUSED`, and `E_SECRET_EXPOSURE`.
Rejected untrusted input is an invalid-input exit `2`; unavailable platform/execution
is exit `3`; unexpected internal failure is exit `5`. No rejected case leaves a partial
artifact.

## 12. Human-open blockers

The following require explicit human resolution and block the affected surface:

1. canonical repository URL/branch/SHA and independent security review;
2. whether CAD/export, Inventor execution, or Blender automation is in v0.1;
3. approved Windows/Inventor and Blender version matrix and disposable test target;
4. trusted template inventory, template hashes, component engineering bindings, and
   target-document identity policy;
5. any signing trust root, private-key custody, remote access, or unattended execution;
6. authorization UI/approver identity and audit retention policy.

Until these are resolved, workers may implement and test generation, validation,
containment, and checksums, but may not claim or exercise external automation.
