#!/usr/bin/env python3
"""Protected R-A-001 source-identity oracle.

The oracle validates evidence and local checkout identity. It never issues a checker
verdict. A valid current candidate exits 2 because independent judgment and reviewed
source-pin promotion are still required.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Mapping


sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
POLICY_REL = "frontier/oracles/r00/source-identity-policy-v1.json"
PHASES = {"baseline_red", "positive", "negative", "candidate", "full_suite"}
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_LOG_BYTES = 8 * 1024 * 1024
GIT_TIMEOUT_SECONDS = 10
SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


class OracleError(ValueError):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def _safe_rel(value: object) -> str | None:
    if not isinstance(value, str) or not value or value.startswith(("/", "~")):
        return None
    if "\\" in value or "\x00" in value:
        return None
    parts = PurePosixPath(value).parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        return None
    return value


def _safe_regular_bytes(root: Path, rel: object, *, limit: int) -> bytes:
    safe = _safe_rel(rel)
    if safe is None:
        raise OracleError("E_PATH", f"unsafe relative path: {rel!r}")
    try:
        root_abs = root.absolute()
        current = root_abs
        if current.is_symlink():
            raise OracleError("E_SYMLINK", f"root is symlinked: {root}")
        for part in PurePosixPath(safe).parts:
            current = current / part
            try:
                metadata = current.lstat()
            except OSError as exc:
                raise OracleError("E_FILE", f"missing bound file: {safe}") from exc
            if stat.S_ISLNK(metadata.st_mode):
                raise OracleError("E_SYMLINK", f"symlinked path component: {safe}")
        resolved_root = root_abs.resolve(strict=True)
        resolved = current.resolve(strict=True)
        try:
            resolved.relative_to(resolved_root)
        except ValueError as exc:
            raise OracleError("E_PATH", f"bound file escapes root: {safe}") from exc
        metadata = resolved.stat()
        if not stat.S_ISREG(metadata.st_mode):
            raise OracleError("E_FILE", f"bound path is not a regular file: {safe}")
        if metadata.st_nlink != 1:
            raise OracleError("E_HARDLINK", f"bound file must have exactly one hard link: {safe}")
        if metadata.st_size > limit:
            raise OracleError("E_FILE_SIZE", f"bound file exceeds size limit: {safe}")
        return resolved.read_bytes()
    except OracleError:
        raise
    except OSError as exc:
        raise OracleError("E_FILE", f"cannot read bound file: {safe}") from exc


def _load_json(root: Path, rel: object) -> dict[str, Any]:
    raw = _safe_regular_bytes(root, rel, limit=MAX_JSON_BYTES)

    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise OracleError("E_JSON_DUPLICATE", f"duplicate JSON key {key!r} in {rel}")
            result[key] = value
        return result

    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_keys)
    except OracleError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OracleError("E_JSON", f"invalid JSON in {rel}") from exc
    if not isinstance(value, dict):
        raise OracleError("E_SCHEMA_FIELDS", f"{rel} must contain an object")
    return value


def _digest_bound_file(root: Path, rel: object, *, limit: int = MAX_LOG_BYTES) -> str:
    return hashlib.sha256(_safe_regular_bytes(root, rel, limit=limit)).hexdigest()


def _exact_fields(value: object, expected: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != expected:
        got = sorted(value) if isinstance(value, dict) else type(value).__name__
        raise OracleError("E_SCHEMA_FIELDS", f"{label} fields mismatch: {got!r}")
    return value


def _string_array(value: object, label: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise OracleError("E_SCHEMA_FIELDS", f"{label} must be a non-empty-string array")
    return value


def _normalize_url(value: object) -> str:
    if not isinstance(value, str):
        return ""
    normalized = value.strip().rstrip("/")
    if normalized.endswith(".git"):
        normalized = normalized[:-4]
    match = re.fullmatch(r"git@github\.com:(.+)", normalized)
    if match:
        normalized = f"https://github.com/{match.group(1)}"
    return normalized.lower()


def _safe_reference(value: object) -> bool:
    if not isinstance(value, str) or not value or "\x00" in value or "\\" in value:
        return False
    text = value
    if text.startswith("LIM:"):
        text = text[4:]
    elif text.startswith("BildingBlocks:"):
        text = text[len("BildingBlocks:"):]
    if text.startswith(("/", "~")) or "://" in text:
        return False
    path_part = text.split(":", 1)[0]
    return all(part not in {"", ".", ".."} for part in PurePosixPath(path_part).parts)


def load_policy() -> dict[str, Any]:
    policy = _load_json(ROOT, POLICY_REL)
    _exact_fields(
        policy,
        {
            "schema_version", "check_id", "candidate_success_label", "candidate_block_label",
            "candidate_paths", "publication", "sources", "finding_register", "logs",
            "formal_state", "bootstrap_acceptance_state", "fixtures",
        },
        "policy",
    )
    if policy.get("schema_version") != "frontier/r00-source-identity-policy-v1":
        raise OracleError("E_POLICY", "unknown policy schema")
    if policy.get("check_id") != "R-A-001":
        raise OracleError("E_POLICY", "policy check_id mismatch")
    return policy


def _source_lock_normalized(doc: dict[str, Any]) -> dict[str, Any]:
    _exact_fields(doc, {"schema_version", "finding_register", "sources"}, "sources.lock")
    if doc.get("schema_version") != "2.0":
        raise OracleError("E_SCHEMA_FIELDS", "sources.lock schema mismatch")
    register = _exact_fields(doc["finding_register"], {"path", "sha256", "mutable"}, "source lock register")
    if register.get("mutable") is not False:
        raise OracleError("E_REGISTER_DIGEST", "finding register must be immutable")
    sources = _exact_fields(doc["sources"], {"frontier_run", "lim", "bildingblocks"}, "source lock sources")
    frontier = _exact_fields(
        sources["frontier_run"],
        {"repository", "base_branch", "reviewed_sha", "canonical_freshness", "publication_path"},
        "source lock frontier_run",
    )
    lim = _exact_fields(
        sources["lim"],
        {
            "repository", "base_branch", "reviewed_sha", "observed_head_sha",
            "revalidation_candidate_sha", "revalidation_state", "revalidation_evidence",
            "local_reference_sha", "canonical_freshness", "baseline", "work_branches",
        },
        "source lock lim",
    )
    bildingblocks = _exact_fields(
        sources["bildingblocks"],
        {
            "repository", "base_branch", "reviewed_sha", "observed_head_sha",
            "revalidation_candidate_sha", "revalidation_state", "revalidation_evidence",
            "canonical_freshness", "baseline", "work_branches",
        },
        "source lock bildingblocks",
    )
    if frontier.get("canonical_freshness") != "PINNED" or frontier.get("publication_path") != (
        "programs/bildingblocks-lim-completion-2026-07/portable"
    ):
        raise OracleError("E_SOURCE_LOCK", "frontier governance lock metadata mismatch")
    for name, source in (("lim", lim), ("bildingblocks", bildingblocks)):
        if source.get("canonical_freshness") != "REVALIDATION_REQUIRED":
            raise OracleError("E_SOURCE_LOCK", f"{name} freshness state mismatch")
        _string_array(source.get("work_branches"), f"{name}.work_branches")
    return {
        "frontier_run": {
            "repository": frontier.get("repository"), "branch": frontier.get("base_branch"),
            "reviewed_sha": frontier.get("reviewed_sha"),
        },
        "lim": {
            "repository": lim.get("repository"), "branch": lim.get("base_branch"),
            "reviewed_sha": lim.get("reviewed_sha"), "observed_head_sha": lim.get("observed_head_sha"),
            "revalidation_candidate_sha": lim.get("revalidation_candidate_sha"),
            "revalidation_state": lim.get("revalidation_state"),
            "revalidation_evidence": lim.get("revalidation_evidence"),
        },
        "bildingblocks": {
            "repository": bildingblocks.get("repository"), "branch": bildingblocks.get("base_branch"),
            "reviewed_sha": bildingblocks.get("reviewed_sha"),
            "observed_head_sha": bildingblocks.get("observed_head_sha"),
            "revalidation_candidate_sha": bildingblocks.get("revalidation_candidate_sha"),
            "revalidation_state": bildingblocks.get("revalidation_state"),
            "revalidation_evidence": bildingblocks.get("revalidation_evidence"),
        },
        "register": {"path": register.get("path"), "sha256": register.get("sha256")},
    }


def _register_normalized(doc: dict[str, Any]) -> list[str]:
    _exact_fields(doc, {"schema_version", "review_date", "findings"}, "finding register")
    if doc.get("schema_version") != "1.0" or not isinstance(doc.get("review_date"), str):
        raise OracleError("E_SCHEMA_FIELDS", "finding register header mismatch")
    findings = doc.get("findings")
    if not isinstance(findings, list):
        raise OracleError("E_SCHEMA_FIELDS", "finding register findings must be an array")
    ids: list[str] = []
    for pos, finding in enumerate(findings):
        item = _exact_fields(
            finding, {"id", "severity", "summary", "source_refs", "packages"},
            f"finding register[{pos}]",
        )
        if not isinstance(item.get("id"), str) or not isinstance(item.get("summary"), str):
            raise OracleError("E_SCHEMA_FIELDS", f"finding register[{pos}] text fields invalid")
        _string_array(item.get("source_refs"), f"finding register[{pos}].source_refs")
        _string_array(item.get("packages"), f"finding register[{pos}].packages")
        if any(not _safe_reference(ref) for ref in item["source_refs"]):
            raise OracleError("E_PATH", f"unsafe register reference for {item.get('id')}")
        ids.append(item["id"])
    return ids


def _identity_normalized(doc: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    _exact_fields(
        doc,
        {
            "schema_version", "package_id", "evidence_kind", "collected_on", "finding_register",
            "publication_context", "sources", "command_evidence", "formal_review",
        },
        "source identity",
    )
    if doc.get("schema_version") != "bildingblocks-lim/r00-source-identity-v1" or doc.get("package_id") != "R-00":
        raise OracleError("E_SCHEMA_FIELDS", "source identity header mismatch")
    if doc.get("evidence_kind") != "source_identity_candidate" or not isinstance(doc.get("collected_on"), str):
        raise OracleError("E_SCHEMA_FIELDS", "source identity kind/date mismatch")
    register = _exact_fields(doc["finding_register"], {"path", "sha256", "mutable"}, "identity register")
    publication = _exact_fields(
        doc["publication_context"], {"repository", "branch", "base_commit", "base_tree"},
        "publication context",
    )
    sources = doc.get("sources")
    if not isinstance(sources, list):
        raise OracleError("E_SCHEMA_FIELDS", "identity sources must be an array")
    source_map: dict[str, Any] = {}
    for pos, source in enumerate(sources):
        item = _exact_fields(
            source,
            {"id", "repository", "branch", "commit", "tree", "origin_branch_commit", "clean", "role"},
            f"identity source[{pos}]",
        )
        source_id = item.get("id")
        if not isinstance(source_id, str) or source_id in source_map:
            raise OracleError("E_SCHEMA_FIELDS", "identity source IDs invalid or duplicated")
        source_map[source_id] = {key: item.get(key) for key in (
            "repository", "branch", "commit", "tree", "origin_branch_commit", "clean", "role"
        )}
    command = _exact_fields(doc["command_evidence"], {"path", "sha256", "exit_code"}, "identity command")
    if command.get("exit_code") != 0:
        raise OracleError("E_LOG_DIGEST", "identity command did not exit zero")
    review = _exact_fields(
        doc["formal_review"], {"required_role", "required_model_relation", "status", "verdict"},
        "identity formal review",
    )
    if register.get("mutable") is not False:
        raise OracleError("E_REGISTER_DIGEST", "identity register is marked mutable")
    return publication, source_map, command, review


def _project_normalized(doc: dict[str, Any], project: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    common = {
        "schema_version", "package_id", "evidence_kind", "project", "finding_register_sha256",
        "summary", "findings", "formal_status",
    }
    if project == "cross-project":
        expected = common | {"source_commits"}
    else:
        expected = common | {"source_commit", "source_tree", "baseline"}
    _exact_fields(doc, expected, f"{project} revalidation")
    if doc.get("schema_version") != "bildingblocks-lim/r00-finding-revalidation-v1":
        raise OracleError("E_SCHEMA_FIELDS", f"{project} schema mismatch")
    if doc.get("package_id") != "R-00" or doc.get("evidence_kind") != "source_revalidation_candidate":
        raise OracleError("E_SCHEMA_FIELDS", f"{project} header mismatch")
    if doc.get("project") != project:
        raise OracleError("E_SCHEMA_FIELDS", f"{project} project mismatch")
    summary = _exact_fields(doc["summary"], {"CONFIRMED", "CHANGED", "RESOLVED"}, f"{project} summary")
    findings = doc.get("findings")
    if not isinstance(findings, list):
        raise OracleError("E_SCHEMA_FIELDS", f"{project} findings must be an array")
    normalized_findings: list[dict[str, Any]] = []
    for pos, finding in enumerate(findings):
        if not isinstance(finding, dict):
            raise OracleError("E_SCHEMA_FIELDS", f"{project} finding[{pos}] must be an object")
        required = {"id", "disposition", "current_refs", "evidence"}
        allowed = required | {"probe", "uncertainty"}
        if not required.issubset(finding) or not set(finding).issubset(allowed):
            raise OracleError("E_SCHEMA_FIELDS", f"{project} finding[{pos}] fields mismatch")
        refs = _string_array(finding.get("current_refs"), f"{project} finding[{pos}].current_refs")
        if any(not _safe_reference(ref) for ref in refs):
            raise OracleError("E_PATH", f"unsafe current reference in {project} finding[{pos}]")
        if not isinstance(finding.get("id"), str) or not isinstance(finding.get("evidence"), str):
            raise OracleError("E_SCHEMA_FIELDS", f"{project} finding[{pos}] text fields invalid")
        normalized_findings.append({"id": finding.get("id"), "disposition": finding.get("disposition")})
    baseline: dict[str, Any] | None = None
    if project == "lim":
        baseline = _exact_fields(
            doc["baseline"], {"tests", "corpus", "environment", "log_path", "log_sha256"},
            "lim baseline",
        )
        if baseline.get("tests") != "78 passed" or baseline.get("corpus") != "30/30 pairs valid":
            raise OracleError("E_BASELINE", "LIM baseline summary mismatch")
    elif project == "bildingblocks":
        baseline = _exact_fields(
            doc["baseline"], {"tests", "frontend_gate", "blender_gate", "log_path", "log_sha256"},
            "bildingblocks baseline",
        )
        if (
            baseline.get("tests") != "407 passed"
            or baseline.get("frontend_gate") != "NOT_RERUN"
            or baseline.get("blender_gate") != "NOT_RERUN"
        ):
            raise OracleError("E_BASELINE", "BildingBlocks baseline summary mismatch")
    source_commits = doc.get("source_commits") if project == "cross-project" else {project: doc.get("source_commit")}
    source_trees = {} if project == "cross-project" else {project: doc.get("source_tree")}
    return {
        "source_commits": source_commits,
        "source_trees": source_trees,
        "register_digest": doc.get("finding_register_sha256"),
        "summary": summary,
        "findings": normalized_findings,
        "formal_status": doc.get("formal_status"),
    }, baseline


def _result_normalized(doc: dict[str, Any]) -> dict[str, Any]:
    _exact_fields(
        doc,
        {
            "schema_version", "package_id", "status", "formal_status", "finding_summary",
            "source_candidates", "reviewed_source_pins_promoted", "worker_release",
            "acceptance_check", "review", "gate_evidence", "blockers", "next_step",
        },
        "R-00 result",
    )
    if doc.get("schema_version") != "bildingblocks-lim/r00-result-v1" or doc.get("package_id") != "R-00":
        raise OracleError("E_SCHEMA_FIELDS", "R-00 result header mismatch")
    _string_array(doc.get("blockers"), "R-00 blockers")
    if not isinstance(doc.get("next_step"), str) or not doc["next_step"]:
        raise OracleError("E_SCHEMA_FIELDS", "R-00 next_step must be non-empty")
    summary = _exact_fields(
        doc["finding_summary"], {"total", "CONFIRMED", "CHANGED", "RESOLVED"},
        "R-00 finding summary",
    )
    candidates = _exact_fields(doc["source_candidates"], {"lim", "bildingblocks"}, "R-00 source candidates")
    acceptance = _exact_fields(doc["acceptance_check"], {"id", "status", "runner_adapter"}, "R-00 acceptance")
    review = _exact_fields(
        doc["review"], {"required_role", "required_model_relation", "status", "verdict"},
        "R-00 review",
    )
    gate = _exact_fields(doc["gate_evidence"], {"path", "sha256"}, "R-00 gate evidence")
    return {
        "status": doc.get("status"), "formal_status": doc.get("formal_status"),
        "finding_summary": summary, "source_candidates": candidates,
        "reviewed_source_pins_promoted": doc.get("reviewed_source_pins_promoted"),
        "worker_release": doc.get("worker_release"), "acceptance_check": acceptance,
        "review": review, "gate_evidence": gate,
    }


def _checkout_path(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise OracleError("E_LIVE_BINDING", "checkout binding must be absolute")
    current = Path(path.anchor)
    try:
        for part in path.parts[1:]:
            current = current / part
            metadata = current.lstat()
            if stat.S_ISLNK(metadata.st_mode):
                raise OracleError("E_LIVE_BINDING", f"checkout has symlinked component: {path}")
        resolved = path.resolve(strict=True)
        if not resolved.is_dir():
            raise OracleError("E_LIVE_BINDING", f"checkout is not a directory: {path}")
        return resolved
    except OracleError:
        raise
    except OSError as exc:
        raise OracleError("E_LIVE_BINDING", f"checkout binding is unavailable: {path}") from exc


def _git(repo: Path, *args: str) -> str:
    environment = {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "LANG": "C", "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
    }
    command = [
        "git", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}",
        "-C", str(repo), *args,
    ]
    try:
        completed = subprocess.run(
            command, check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="strict", env=environment,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired, UnicodeError) as exc:
        raise OracleError("E_LIVE_GIT", f"git command unavailable or timed out in {repo}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.strip()[:400]
        raise OracleError("E_LIVE_GIT", f"git {' '.join(args)} failed in {repo}: {detail}")
    if len(completed.stdout.encode("utf-8")) > MAX_LOG_BYTES:
        raise OracleError("E_LIVE_GIT", "git output exceeded limit")
    return completed.stdout.strip()


def collect_live_facts(policy: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    sources = policy.get("sources", {})
    for name in ("frontier_run", "lim", "bildingblocks"):
        expected = sources.get(name, {}) if isinstance(sources, dict) else {}
        env_name = expected.get("environment") if isinstance(expected, dict) else None
        configured = os.environ.get(str(env_name), "")
        if not configured:
            raise OracleError("E_LIVE_BINDING", f"missing checkout binding {env_name}")
        checkout = _checkout_path(configured)
        top = Path(_git(checkout, "rev-parse", "--show-toplevel")).resolve(strict=True)
        if top != checkout:
            raise OracleError("E_LIVE_BINDING", f"checkout binding is not repository root: {checkout}")
        result[name] = {
            "repository": _git(checkout, "remote", "get-url", "origin"),
            "branch": _git(checkout, "symbolic-ref", "--quiet", "--short", "HEAD"),
            "commit": _git(checkout, "rev-parse", "HEAD"),
            "tree": _git(checkout, "rev-parse", "HEAD^{tree}"),
            "origin_branch_commit": _git(
                checkout, "rev-parse", f"refs/remotes/origin/{expected.get('branch')}"
            ),
            "clean": _git(checkout, "status", "--porcelain=v1", "--untracked-files=all") == "",
        }
    return result


def load_candidate(policy: Mapping[str, Any], *, live_override: dict[str, Any] | None = None) -> dict[str, Any]:
    paths = policy.get("candidate_paths")
    if not isinstance(paths, dict) or set(paths) != {
        "sources_lock", "finding_register", "source_identity", "lim", "bildingblocks",
        "cross-project", "result",
    }:
        raise OracleError("E_POLICY", "candidate path registry mismatch")
    source_lock = _source_lock_normalized(_load_json(ROOT, paths["sources_lock"]))
    register_path = paths["finding_register"]
    register_doc = _load_json(ROOT, register_path)
    register_ids = _register_normalized(register_doc)
    register_actual = _digest_bound_file(ROOT, register_path, limit=MAX_JSON_BYTES)
    identity_doc = _load_json(ROOT, paths["source_identity"])
    publication, source_facts, identity_command, formal_review = _identity_normalized(identity_doc)
    projects: dict[str, Any] = {}
    baseline_logs: dict[str, dict[str, Any]] = {}
    for project in ("lim", "bildingblocks", "cross-project"):
        normalized, baseline = _project_normalized(_load_json(ROOT, paths[project]), project)
        projects[project] = normalized
        if baseline is not None:
            key = "lim_baseline" if project == "lim" else "bildingblocks_baseline"
            baseline_logs[key] = {"path": baseline.get("log_path"), "declared_digest": baseline.get("log_sha256")}
    result = _result_normalized(_load_json(ROOT, paths["result"]))
    logs = {
        "source_identity": {
            "path": identity_command.get("path"), "declared_digest": identity_command.get("sha256"),
        },
        **baseline_logs,
        "r00_gates": {
            "path": result["gate_evidence"].get("path"),
            "declared_digest": result["gate_evidence"].get("sha256"),
        },
    }
    for entry in logs.values():
        entry["actual_digest"] = _digest_bound_file(ROOT, entry.get("path"))
    return {
        "schema_version": "frontier/r00-normalized-candidate-v1",
        "register": {
            "path": register_path, "declared_digest": source_lock["register"].get("sha256"),
            "actual_digest": register_actual, "ids": register_ids,
        },
        "publication": publication,
        "source_lock": {key: source_lock[key] for key in ("frontier_run", "lim", "bildingblocks")},
        "source_facts": source_facts,
        "projects": projects,
        "logs": logs,
        "result": result,
        "formal_review": formal_review,
        "live": copy.deepcopy(live_override) if live_override is not None else collect_live_facts(policy),
    }


def _schema_error(errors: set[str], value: object, fields: set[str]) -> bool:
    if not isinstance(value, dict) or set(value) != fields:
        errors.add("E_SCHEMA_FIELDS")
        return True
    return False


def validate_normalized(bundle: object, policy: Mapping[str, Any]) -> list[str]:
    errors: set[str] = set()
    top_fields = {
        "schema_version", "register", "publication", "source_lock", "source_facts", "projects",
        "logs", "result", "formal_review", "live",
    }
    if _schema_error(errors, bundle, top_fields):
        if not isinstance(bundle, dict):
            return sorted(errors)
    assert isinstance(bundle, dict)
    if bundle.get("schema_version") != "frontier/r00-normalized-candidate-v1":
        errors.add("E_SCHEMA_FIELDS")

    publication = bundle.get("publication")
    if _schema_error(errors, publication, {"repository", "branch", "base_commit", "base_tree"}):
        publication = {}
    expected_publication = policy.get("publication", {})
    if isinstance(publication, dict) and isinstance(expected_publication, dict):
        if _normalize_url(publication.get("repository")) != _normalize_url(expected_publication.get("repository")):
            errors.add("E_PUBLICATION")
        for field in ("branch", "base_commit", "base_tree"):
            if publication.get(field) != expected_publication.get(field):
                errors.add("E_PUBLICATION")

    register = bundle.get("register")
    if _schema_error(errors, register, {"path", "declared_digest", "actual_digest", "ids"}):
        register = {}
    expected_register = policy.get("finding_register", {})
    partitions = expected_register.get("partitions", {}) if isinstance(expected_register, dict) else {}
    expected_ids = [item for name in ("lim", "bildingblocks", "cross-project") for item in partitions.get(name, [])]
    if isinstance(register, dict):
        if _safe_rel(register.get("path")) is None:
            errors.add("E_PATH")
        if register.get("path") != expected_register.get("path"):
            errors.add("E_PATH")
        expected_digest = expected_register.get("sha256")
        if register.get("declared_digest") != expected_digest or register.get("actual_digest") != expected_digest:
            errors.add("E_REGISTER_DIGEST")
        ids = register.get("ids")
        if not isinstance(ids, list) or ids != expected_ids or len(ids) != len(set(ids)):
            errors.add("E_REGISTER_IDS")

    expected_sources = policy.get("sources", {})
    source_facts = bundle.get("source_facts")
    if _schema_error(errors, source_facts, {"frontier_run", "lim", "bildingblocks"}):
        source_facts = {}
    if isinstance(source_facts, dict) and isinstance(expected_sources, dict):
        for name in ("frontier_run", "lim", "bildingblocks"):
            fact = source_facts.get(name)
            if _schema_error(
                errors, fact,
                {"repository", "branch", "commit", "tree", "origin_branch_commit", "clean", "role"},
            ):
                continue
            expected = expected_sources.get(name, {})
            if _normalize_url(fact.get("repository")) != _normalize_url(expected.get("repository")):
                errors.add("E_SOURCE_REPOSITORY")
            if fact.get("branch") != expected.get("branch"):
                errors.add("E_SOURCE_BRANCH")
            if fact.get("commit") != expected.get("commit"):
                errors.add("E_SOURCE_COMMIT")
            if fact.get("tree") != expected.get("tree"):
                errors.add("E_SOURCE_TREE")
            if fact.get("origin_branch_commit") != expected.get("commit"):
                errors.add("E_SOURCE_ORIGIN_HEAD")
            if fact.get("clean") is not True:
                errors.add("E_SOURCE_CLEAN")
            if fact.get("role") != expected.get("role"):
                errors.add("E_SOURCE_ROLE")

    source_lock = bundle.get("source_lock")
    if _schema_error(errors, source_lock, {"frontier_run", "lim", "bildingblocks"}):
        source_lock = {}
    if isinstance(source_lock, dict) and isinstance(expected_sources, dict):
        frontier = source_lock.get("frontier_run")
        if _schema_error(errors, frontier, {"repository", "branch", "reviewed_sha"}):
            frontier = {}
        if isinstance(frontier, dict):
            expected = expected_sources.get("frontier_run", {})
            if _normalize_url(frontier.get("repository")) != _normalize_url(expected.get("repository")):
                errors.add("E_SOURCE_REPOSITORY")
            if frontier.get("branch") != expected.get("branch"):
                errors.add("E_SOURCE_BRANCH")
            if frontier.get("reviewed_sha") != expected.get("commit"):
                errors.add("E_PIN_OVERCLAIM")
        for name in ("lim", "bildingblocks"):
            locked = source_lock.get(name)
            expected_fields = {
                "repository", "branch", "reviewed_sha", "observed_head_sha",
                "revalidation_candidate_sha", "revalidation_state", "revalidation_evidence",
            }
            if _schema_error(errors, locked, expected_fields):
                continue
            expected = expected_sources.get(name, {})
            if _normalize_url(locked.get("repository")) != _normalize_url(expected.get("repository")):
                errors.add("E_SOURCE_REPOSITORY")
            if locked.get("branch") != expected.get("branch"):
                errors.add("E_SOURCE_BRANCH")
            if locked.get("observed_head_sha") != expected.get("commit") or locked.get(
                "revalidation_candidate_sha"
            ) != expected.get("commit"):
                errors.add("E_SOURCE_COMMIT")
            if locked.get("reviewed_sha") != "OPEN":
                errors.add("E_PIN_OVERCLAIM")
            if locked.get("revalidation_state") != "EVIDENCE_COLLECTED_NOT_JUDGED":
                errors.add("E_FORMAL_OVERCLAIM")
            expected_evidence = f"04_INPUTS/revalidation/R-00-{name}.json"
            if locked.get("revalidation_evidence") != expected_evidence:
                errors.add("E_PATH")

    projects = bundle.get("projects")
    if _schema_error(errors, projects, {"lim", "bildingblocks", "cross-project"}):
        projects = {}
    seen: dict[str, str] = {}
    dispositions: dict[str, str] = {}
    duplicate = False
    invalid_disposition = False
    partition_error = False
    if isinstance(projects, dict):
        for project in ("lim", "bildingblocks", "cross-project"):
            value = projects.get(project)
            if _schema_error(
                errors, value,
                {"source_commits", "source_trees", "register_digest", "summary", "findings", "formal_status"},
            ):
                continue
            assert isinstance(value, dict)
            expected_commit_names = {project} if project != "cross-project" else {"lim", "bildingblocks"}
            commits = value.get("source_commits")
            if not isinstance(commits, dict) or set(commits) != expected_commit_names:
                errors.add("E_SOURCE_COMMIT")
            else:
                for source_name, commit in commits.items():
                    if commit != expected_sources.get(source_name, {}).get("commit"):
                        errors.add("E_SOURCE_COMMIT")
            trees = value.get("source_trees")
            expected_tree_names = set() if project == "cross-project" else {project}
            if not isinstance(trees, dict) or set(trees) != expected_tree_names:
                errors.add("E_SOURCE_TREE")
            else:
                for source_name, tree in trees.items():
                    if tree != expected_sources.get(source_name, {}).get("tree"):
                        errors.add("E_SOURCE_TREE")
            if value.get("register_digest") != expected_register.get("sha256"):
                errors.add("E_REGISTER_DIGEST")
            if value.get("formal_status") != policy.get("formal_state", {}).get("formal_status"):
                errors.add("E_FORMAL_OVERCLAIM")
            findings = value.get("findings")
            if not isinstance(findings, list):
                errors.add("E_SCHEMA_FIELDS")
                continue
            for finding in findings:
                if not isinstance(finding, dict) or set(finding) != {"id", "disposition"}:
                    errors.add("E_SCHEMA_FIELDS")
                    continue
                finding_id = finding.get("id")
                disposition = finding.get("disposition")
                if not isinstance(finding_id, str):
                    errors.add("E_SCHEMA_FIELDS")
                    continue
                if finding_id in seen:
                    duplicate = True
                    errors.add("E_FINDING_DUPLICATE")
                    continue
                seen[finding_id] = project
                if disposition not in {"CONFIRMED", "CHANGED", "RESOLVED"}:
                    invalid_disposition = True
                    errors.add("E_FINDING_DISPOSITION")
                else:
                    dispositions[finding_id] = disposition
    if set(seen) != set(expected_ids):
        errors.add("E_FINDING_COVERAGE")
    elif not duplicate:
        for project, ids in partitions.items():
            if any(seen.get(finding_id) != project for finding_id in ids):
                partition_error = True
                errors.add("E_FINDING_PARTITION")
    coverage_clean = set(seen) == set(expected_ids) and not duplicate and not partition_error and not invalid_disposition
    if coverage_clean and isinstance(projects, dict):
        aggregate = {"CONFIRMED": 0, "CHANGED": 0, "RESOLVED": 0}
        for project in ("lim", "bildingblocks", "cross-project"):
            actual = {"CONFIRMED": 0, "CHANGED": 0, "RESOLVED": 0}
            for finding_id in partitions.get(project, []):
                actual[dispositions[finding_id]] += 1
            declared = projects.get(project, {}).get("summary") if isinstance(projects.get(project), dict) else None
            if declared != actual:
                errors.add("E_PROJECT_SUMMARY")
            for key, value in actual.items():
                aggregate[key] += value
        if aggregate != expected_register.get("expected_counts"):
            errors.add("E_FINDING_COUNTS")

    logs = bundle.get("logs")
    expected_logs = policy.get("logs", {})
    if _schema_error(errors, logs, {"source_identity", "lim_baseline", "bildingblocks_baseline", "r00_gates"}):
        logs = {}
    if isinstance(logs, dict) and isinstance(expected_logs, dict):
        for name, expected in expected_logs.items():
            log = logs.get(name)
            if _schema_error(errors, log, {"path", "declared_digest", "actual_digest"}):
                continue
            if _safe_rel(log.get("path")) is None or log.get("path") != expected.get("path"):
                errors.add("E_PATH")
            if log.get("declared_digest") != expected.get("sha256") or log.get("actual_digest") != expected.get("sha256"):
                errors.add("E_LOG_DIGEST")

    result = bundle.get("result")
    result_fields = {
        "status", "formal_status", "finding_summary", "source_candidates",
        "reviewed_source_pins_promoted", "worker_release", "acceptance_check", "review", "gate_evidence",
    }
    if _schema_error(errors, result, result_fields):
        result = {}
    formal = policy.get("formal_state", {})
    if isinstance(result, dict):
        if result.get("status") != "PARTIAL" or result.get("formal_status") != formal.get("formal_status"):
            errors.add("E_FORMAL_OVERCLAIM")
        expected_counts = expected_register.get("expected_counts", {})
        expected_result_counts = {"total": len(expected_ids), **expected_counts}
        if result.get("finding_summary") != expected_result_counts:
            errors.add("E_RESULT_COUNTS")
        expected_candidates = {
            "lim": expected_sources.get("lim", {}).get("commit"),
            "bildingblocks": expected_sources.get("bildingblocks", {}).get("commit"),
        }
        if result.get("source_candidates") != expected_candidates:
            errors.add("E_SOURCE_COMMIT")
        if result.get("reviewed_source_pins_promoted") is not False:
            errors.add("E_PIN_OVERCLAIM")
        if result.get("worker_release") != formal.get("worker_release"):
            errors.add("E_RELEASE_OVERCLAIM")
        if result.get("acceptance_check") != policy.get("bootstrap_acceptance_state"):
            errors.add("E_FORMAL_OVERCLAIM")
        if result.get("review") != {
            "required_role": formal.get("required_role"),
            "required_model_relation": formal.get("required_model_relation"),
            "status": formal.get("review_status"),
            "verdict": formal.get("verdict"),
        }:
            errors.add("E_FORMAL_OVERCLAIM")
        gate = result.get("gate_evidence")
        expected_gate = expected_logs.get("r00_gates", {}) if isinstance(expected_logs, dict) else {}
        if gate != {"path": expected_gate.get("path"), "sha256": expected_gate.get("sha256")}:
            errors.add("E_LOG_DIGEST")

    review = bundle.get("formal_review")
    expected_review = {
        "required_role": formal.get("required_role"),
        "required_model_relation": formal.get("required_model_relation"),
        "status": formal.get("review_status"),
        "verdict": formal.get("verdict"),
    }
    if review != expected_review:
        errors.add("E_FORMAL_OVERCLAIM")

    live = bundle.get("live")
    if _schema_error(errors, live, {"frontier_run", "lim", "bildingblocks"}):
        live = {}
    if isinstance(live, dict) and isinstance(expected_sources, dict):
        for name in ("frontier_run", "lim", "bildingblocks"):
            fact = live.get(name)
            if _schema_error(
                errors, fact, {"repository", "branch", "commit", "tree", "origin_branch_commit", "clean"}
            ):
                continue
            expected = expected_sources.get(name, {})
            if _normalize_url(fact.get("repository")) != _normalize_url(expected.get("repository")):
                errors.add("E_LIVE_REPOSITORY")
            if fact.get("branch") != expected.get("branch"):
                errors.add("E_LIVE_BRANCH")
            if fact.get("commit") != expected.get("commit"):
                errors.add("E_LIVE_COMMIT")
            if fact.get("tree") != expected.get("tree"):
                errors.add("E_LIVE_TREE")
            if fact.get("origin_branch_commit") != expected.get("commit"):
                errors.add("E_LIVE_ORIGIN_HEAD")
            if fact.get("clean") is not True:
                errors.add("E_LIVE_DIRTY")
    return sorted(errors)


def _get_parent(subject: Any, path: list[Any]) -> tuple[Any, Any]:
    if not path:
        raise OracleError("E_FIXTURE", "mutation path cannot be empty")
    current = subject
    for component in path[:-1]:
        if isinstance(component, int):
            if not isinstance(current, list) or component < 0 or component >= len(current):
                raise OracleError("E_FIXTURE", f"invalid mutation index: {component}")
            current = current[component]
        else:
            if not isinstance(current, dict) or component not in current:
                raise OracleError("E_FIXTURE", f"invalid mutation key: {component}")
            current = current[component]
    return current, path[-1]


def apply_mutation(subject: dict[str, Any], case: Mapping[str, Any]) -> dict[str, Any]:
    mutated = copy.deepcopy(subject)
    operation = case.get("operation")
    path = case.get("path")
    if not isinstance(path, list):
        raise OracleError("E_FIXTURE", "mutation path must be an array")
    parent, key = _get_parent(mutated, path)
    if operation == "set":
        if isinstance(parent, list) and isinstance(key, int):
            parent[key] = copy.deepcopy(case.get("value"))
        elif isinstance(parent, dict) and isinstance(key, str):
            parent[key] = copy.deepcopy(case.get("value"))
        else:
            raise OracleError("E_FIXTURE", "set mutation target mismatch")
    elif operation == "append":
        target = parent[key] if isinstance(parent, dict) else parent[key]
        if not isinstance(target, list):
            raise OracleError("E_FIXTURE", "append target is not an array")
        target.append(copy.deepcopy(case.get("value")))
    elif operation == "delete":
        if isinstance(parent, list) and isinstance(key, int):
            del parent[key]
        elif isinstance(parent, dict) and isinstance(key, str):
            del parent[key]
        else:
            raise OracleError("E_FIXTURE", "delete mutation target mismatch")
    elif operation == "move":
        if not isinstance(parent, list) or not isinstance(key, int):
            raise OracleError("E_FIXTURE", "move source is not an array element")
        value = parent.pop(key)
        destination = case.get("destination")
        if not isinstance(destination, list):
            raise OracleError("E_FIXTURE", "move destination must be an array path")
        dest_parent, dest_key = _get_parent(mutated, destination)
        target = dest_parent[dest_key] if isinstance(dest_parent, dict) else dest_parent[dest_key]
        if not isinstance(target, list):
            raise OracleError("E_FIXTURE", "move destination is not an array")
        target.append(value)
    else:
        raise OracleError("E_FIXTURE", f"unknown mutation operation: {operation}")
    return mutated


def _load_fixture(rel: str) -> dict[str, Any]:
    return _load_json(ROOT, rel)


def run_mutation_suite(policy: Mapping[str, Any], suite_rel: str) -> int:
    suite = _load_fixture(suite_rel)
    _exact_fields(suite, {"schema_version", "fixture_id", "base_fixture", "cases"}, "mutation suite")
    if suite.get("schema_version") != "frontier/r00-mutation-suite-v1":
        print("ERROR E_FIXTURE mutation suite schema mismatch")
        return 1
    base_rel = suite.get("base_fixture")
    if not isinstance(base_rel, str):
        print("ERROR E_FIXTURE mutation suite base path mismatch")
        return 1
    base = _load_fixture(base_rel)
    base_errors = validate_normalized(base, policy)
    if base_errors:
        print(f"ERROR E_FIXTURE invalid base fixture: {','.join(base_errors)}")
        return 1
    cases = suite.get("cases")
    if not isinstance(cases, list) or not cases:
        print("ERROR E_FIXTURE mutation suite has no cases")
        return 1
    seen: set[str] = set()
    for raw_case in cases:
        if not isinstance(raw_case, dict):
            print("ERROR E_FIXTURE mutation case must be an object")
            return 1
        allowed = {"id", "operation", "path", "value", "destination", "expected_error_codes"}
        if not {"id", "operation", "path", "expected_error_codes"}.issubset(raw_case) or not set(raw_case).issubset(allowed):
            print("ERROR E_FIXTURE mutation case fields mismatch")
            return 1
        case_id = raw_case.get("id")
        expected = raw_case.get("expected_error_codes")
        if not isinstance(case_id, str) or not case_id or case_id in seen:
            print("ERROR E_FIXTURE mutation case id invalid or duplicated")
            return 1
        if not isinstance(expected, list) or any(not isinstance(item, str) for item in expected):
            print(f"ERROR E_FIXTURE expected codes invalid for {case_id}")
            return 1
        seen.add(case_id)
        try:
            mutated = apply_mutation(base, raw_case)
        except OracleError as exc:
            print(f"ERROR {exc.code} {case_id}: {exc.detail}")
            return 1
        actual = validate_normalized(mutated, policy)
        if actual != sorted(expected):
            print(f"ERROR E_MUTATION_EXPECTATION {case_id}: expected {sorted(expected)}, got {actual}")
            return 1
        print(f"CONTROL_OK {case_id}: {','.join(actual)}")
    return 0


def phase_positive(policy: Mapping[str, Any]) -> int:
    fixture = _load_fixture(policy["fixtures"]["positive"])
    errors = validate_normalized(fixture, policy)
    if errors:
        print(f"ERROR positive control: {','.join(errors)}")
        return 1
    print("CONTROL_VALID_NOT_A_VERDICT positive")
    return 0


def phase_baseline(policy: Mapping[str, Any]) -> int:
    return run_mutation_suite(policy, policy["fixtures"]["baseline_red"])


def phase_negative(policy: Mapping[str, Any]) -> int:
    return run_mutation_suite(policy, policy["fixtures"]["negative"])


def phase_candidate(policy: Mapping[str, Any]) -> int:
    try:
        candidate = load_candidate(policy)
    except OracleError as exc:
        print(f"BLOCKED {exc.code} {exc.detail}")
        return 2 if exc.code == "E_LIVE_BINDING" else 1
    errors = validate_normalized(candidate, policy)
    if errors:
        print(f"ERROR candidate evidence: {','.join(errors)}")
        return 1
    print(policy["candidate_success_label"])
    print(policy["candidate_block_label"])
    print("offline remote-tracking refs verified; remote freshness and independent judgment remain external")
    return 2


def phase_full_suite(policy: Mapping[str, Any]) -> int:
    for handler in (phase_baseline, phase_positive, phase_negative):
        result = handler(policy)
        if result != 0:
            return result
    return phase_candidate(policy)


def run_phase(phase: str) -> int:
    try:
        policy = load_policy()
        if phase == "baseline_red":
            return phase_baseline(policy)
        if phase == "positive":
            return phase_positive(policy)
        if phase == "negative":
            return phase_negative(policy)
        if phase == "candidate":
            return phase_candidate(policy)
        if phase == "full_suite":
            return phase_full_suite(policy)
    except OracleError as exc:
        print(f"ERROR {exc.code} {exc.detail}")
        return 1
    raise AssertionError(phase)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", required=True)
    parser.add_argument("--phase", required=True, choices=sorted(PHASES))
    args = parser.parse_args()
    if args.check != "R-A-001":
        print("BLOCKED check id is not R-A-001")
        return 2
    required_envelope = {
        "WORKROOM_CONTROLLED_RUNNER": "1",
        "WORKROOM_NETWORK_DISABLED": "1",
        "WORKROOM_CREDENTIALS_ABSENT": "1",
    }
    for name, expected in required_envelope.items():
        if os.environ.get(name) != expected:
            print(f"BLOCKED controlled-runner envelope missing {name}={expected}")
            return 2
    return run_phase(args.phase)


if __name__ == "__main__":
    raise SystemExit(main())
