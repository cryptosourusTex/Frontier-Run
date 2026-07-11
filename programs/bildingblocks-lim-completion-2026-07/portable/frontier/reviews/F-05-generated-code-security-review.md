# F-05 review — generated-code security contract v0.2

**Verdict:** `ABSTAIN`  
**Content assessment:** fail-closed design is implementable; external automation remains
unavailable.  
**Source freshness:** `ABSTAIN`; the reviewed BildingBlocks snapshot has no canonical
Git SHA.  
**Independence:** this is the security-judge remediation record. The same actor revised
v0.2 and therefore does not self-certify `PASS`.

## Evidence reviewed

- `frontier/GENERATED_CODE_SECURITY_CONTRACT.md` v0.2;
- `frontier/oracles/bildingblocks/generated-code-policy-v1.json`;
- local `inventor_bridge/ilogic_generator.py`, `template_manager.py`, `com_interface.py`,
  component `inventor.yaml`, schema meta-spec, Blender/state paths, CLI export, and
  existing security tests;
- original findings `BB-REV-05`, `BB-REV-09`, and `BB-REV-10` plus adjacent path and
  false-success surfaces.

## Remediation achieved in v0.2

1. Trust is classified explicitly: component/LLM/path/checksum data remains untrusted,
   and repository presence alone cannot promote raw schema code (`GENERATED_CODE_SECURITY_CONTRACT.md:11-27`).
2. Executable templates are reviewed, hash-pinned package source selected by manifest;
   raw schema `code_template` and transform expressions cannot execute (`:29-49`).
3. Exact ASCII identifier grammars, declared bindings, and case-fold collision checks
   replace an unspecified allowlist (`:51-63`).
4. Only finite numeric and boolean VB literals are supported; strings/enums use typed
   API/manifest lookup, and Python bool/numeric fall-through is forbidden (`:65-89`).
5. Central containment covers schema creation, templates, state files, generated output,
   export, and target documents, including symlink and TOCTOU controls (`:91-109`).
6. Generation is separated from COM, Blender, subprocess, network, update, save, and
   execution; later execution requires an exact single-use artifact/document
   authorization record (`:111-136`).
7. Unsupported platforms and Blender dynamic execution fail without artifacts
   (`:138-149`).
8. Checksum normalization, manifest coverage, verification-before-generation, and
   honest no-signing language are specified (`:151-174`).
9. Secret redaction and immutable hostile-oracle requirements replace tautological
   substring tests (`:176-208`).
10. Stable errors and human-reserved platform/template/authorization/signing decisions
    are explicit (`:210-233`).

## Why this review cannot PASS yet

1. Pin the canonical source SHA and re-run the source/call-path review.
2. Obtain a different security checker/model family and bind its receipt to exact
   contract, policy, source, and candidate hashes.
3. Human-select whether Inventor/CAD or Blender automation is in v0.1. Until selected,
   those execution surfaces must remain unavailable.
4. If selected, approve exact platform versions, trusted template inventory and hashes,
   target-document identity, authorization UI/approver policy, and audit retention.
5. Materialize the hostile cases as an immutable executable oracle outside worker write
   scope, including filesystem and no-external-call instrumentation.
6. Prove the generated-code call graph has no route from LLM, bridge, server, watcher,
   handler, CI, or fallback logic to execution.

## Independent reviewer attack list

The next reviewer must at least try:

- identifier quotes, CR/LF, NUL, comment syntax, Unicode confusables, punctuation, and
  case-fold collisions;
- missing/duplicate/unknown bindings, type/unit mismatch, missing parameter values, and
  raw transform expressions;
- raw `code_template`, template-ID substitution, LLM-selected template/name/path, and
  untrusted text copied into comments or logs;
- `End Sub`, `End If`, assignment, method/save calls, booleans, huge numbers, NaN/Inf,
  strings, enums, nulls, and containers;
- absolute/POSIX/Windows/UNC/traversal/confusable paths, symlink escape, suffix swap,
  parent replacement, existing target, and atomic-rename failure;
- missing/extra/tampered checksum files, checksum-field self-reference, unknown
  algorithm, key-order/line-ending changes, and schema-signing wording;
- direct and indirect COM, `bpy`, `eval`, `exec`, subprocess, shell, network, document
  update/save, file-watcher, and handler execution routes;
- non-Windows and unknown Inventor versions, absent target, artifact/document hash
  mismatch, expired/reused authorization, and remote/LLM authorization attempts;
- planted secrets in configuration, exceptions, logs, receipts, and generated metadata.

Every rejection must prove stable error/exit, no artifact, no external call, and no
secret/private-path disclosure. A request to run real CAD/Blender automation, handle
private keys, or broaden trust requires `ABSTAIN` and human escalation.
