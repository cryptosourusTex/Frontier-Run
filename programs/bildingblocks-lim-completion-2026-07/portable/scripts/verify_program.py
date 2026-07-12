#!/usr/bin/env python3
"""Dependency-free linter, packet renderer, and receipt verifier for this room."""

from __future__ import annotations

import argparse
import contextlib
import copy
import fnmatch
import hashlib
import hmac
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
INPUTS = ROOT / "04_INPUTS"
PACKAGES_PATH = INPUTS / "work_packages.json"
FINDINGS_PATH = INPUTS / "review-findings.json"
SOURCES_PATH = INPUTS / "sources.lock.json"
MATRIX_PATH = ROOT / "frontier/ACCEPTANCE_MATRIX.json"
REVIEWS_PATH = ROOT / "frontier/REVIEWS.json"
DECISIONS_PATH = ROOT / "control/decisions.json"
AUDITIONS_PATH = ROOT / "control/auditions.json"
RECEIPT_SCHEMA_PATH = ROOT / "schemas/receipt.schema.json"
EVIDENCE_ROOT = ROOT / "evidence"

ROOT_REQUIRED = [
    "README.md",
    "00_REGIME.md",
    "01_STATE.md",
    "02_MISSION.md",
    "03_CONSTRAINTS.md",
    "04_INPUTS/MANIFEST.md",
    "04_INPUTS/sources.lock.json",
    "04_INPUTS/review-findings.json",
    "04_INPUTS/work_packages.json",
    "04_INPUTS/REMEDIATION_REGISTER.md",
    "05_OUTPUT_CONTRACT.md",
    "06_LOG.md",
    "_AUTH_QUEUE.md",
    "_DECISION_AGENDA.md",
    "ORG_CHART.md",
    "ROUTER_POLICY.md",
    "FRONTIER_WORK_FORM.md",
    "frontier/FRONTIER_DECISION_RECORD.md",
    "frontier/LIM_GATE_CONTRACT.md",
    "frontier/LIM_TRAINING_EVAL_CONTRACT.md",
    "frontier/BILDINGBLOCKS_RUNTIME_CONTRACT.md",
    "frontier/BILDINGBLOCKS_COMPONENT_SCOPE.md",
    "frontier/GENERATED_CODE_SECURITY_CONTRACT.md",
    "frontier/ADVISORY_BRIDGE_CONTRACT.md",
    "frontier/ACCEPTANCE_MATRIX.json",
    "frontier/ORACLE_LOCK.json",
    "frontier/bootstrap/R-A-001.bootstrap-lock.json",
    "frontier/fixtures/r00/adversarial-mutations-v1.json",
    "frontier/fixtures/r00/baseline-red-v1.json",
    "frontier/fixtures/r00/valid-candidate-v1.json",
    "frontier/oracles/r00/source-identity-policy-v1.json",
    "frontier/runners/r00_source_identity.py",
    "frontier/R00_BOOTSTRAP_REVIEW.md",
    "frontier/REVIEWS.json",
    "templates/WORKER_PACKET.md",
    "templates/CHECKER_PACKET.md",
    "schemas/receipt.schema.json",
    "control/roles.json",
    "control/auditions.json",
    "control/decisions.json",
    "control/state-events.json",
    "control/NATIVE_RUNTIME_LOCK.json",
    "scripts/frozen_check.py",
    "scripts/native_binding.py",
    "scripts/test_native_binding.py",
    "scripts/test_r00_source_identity.py",
    "scripts/test_verify_program.py",
    "AUDITIONS.md",
    "GITHUB_PUBLICATION.md",
    "LOWER_TIER_EXECUTION_HANDOFF.md",
    "RESULT.md",
    "HARVEST.md",
]

ROOM_REQUIRED = [
    "00_REGIME.md",
    "01_STATE.md",
    "02_MISSION.md",
    "03_CONSTRAINTS.md",
    "04_INPUTS/MANIFEST.md",
    "05_OUTPUT_CONTRACT.md",
    "06_LOG.md",
    "CONTINUATION_PROMPT.md",
]

SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
ID = re.compile(r"^(?:[A-Z]+-[0-9]{2}|F-LOCK)$")
FORBIDDEN_ARG_FRAGMENTS = (";", "&&", "||", "`", "$(", "|", ">", "<")
RECEIPT_SCHEMA_VERSION = "2.0"
PHASES = ("baseline_red", "positive", "negative", "candidate", "full_suite")
KNOWN_REPOSITORIES = {"workroom", "LIM", "BildingBlocks"}
SAFE_CWD_TOKENS = {
    "workroom",
    "LIM",
    "BildingBlocks",
    "BildingBlocks/control_panel",
    "integration",
}
FORBIDDEN_EXECUTABLES = {
    "bash", "sh", "zsh", "fish", "dash", "powershell", "pwsh", "cmd",
    "rm", "rmdir", "mv", "dd", "mkfs", "curl", "wget", "ssh", "scp",
    "rsync", "nc", "netcat", "socat", "osascript", "open",
}
FORBIDDEN_GIT_SUBCOMMANDS = {
    "push", "merge", "rebase", "reset", "checkout", "switch", "tag", "commit",
    "cherry-pick", "revert", "clean", "branch", "remote", "fetch", "pull",
}
FORBIDDEN_NPM_SUBCOMMANDS = {"publish", "exec", "login", "logout", "owner", "token"}


class ProgramError(ValueError):
    pass


NATIVE_REPORT_SCHEMA = "bildingblocks-lim/native-binding-report-v1"
NATIVE_REPORT_FIELDS = {
    "schema_version", "integrity_errors", "authority_blocks",
    "binding_sha256", "release_ready",
}


def _native_binding_report(package_id: str) -> dict[str, Any]:
    """Run the verifier in an isolated Python process and parse one strict report."""
    environment = {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "HOME": "/nonexistent",
        "LANG": "C",
        "LC_ALL": "C",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    for name in ("WORKROOM_NATIVE_RUN_ROOT", "WORKROOM_FRONTIER_RUN_CHECKOUT"):
        value = os.environ.get(name)
        if value is not None:
            environment[name] = value
    try:
        completed = subprocess.run(
            [
                sys.executable, "-I", "-S", "-B",
                str(ROOT / "scripts/native_binding.py"), "status-json", package_id,
            ],
            cwd="/",
            env=environment,
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProgramError(f"isolated native binding verifier failed to execute: {exc}") from exc
    if len(completed.stdout) > 64 * 1024 or len(completed.stderr) > 64 * 1024:
        raise ProgramError("isolated native binding verifier output exceeded its limit")

    def reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ProgramError(f"duplicate native binding report key: {key}")
            result[key] = value
        return result

    try:
        report = json.loads(
            completed.stdout.decode("utf-8"), object_pairs_hook=reject_duplicates
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        detail = completed.stderr.decode("utf-8", "replace").strip()
        raise ProgramError(f"invalid isolated native binding report: {detail or exc}") from exc
    if not isinstance(report, dict) or set(report) != NATIVE_REPORT_FIELDS:
        raise ProgramError("isolated native binding report fields are not exact")
    if report.get("schema_version") != NATIVE_REPORT_SCHEMA:
        raise ProgramError("isolated native binding report schema is unsupported")
    for field in ("integrity_errors", "authority_blocks"):
        value = report.get(field)
        if not isinstance(value, list) or any(
            not isinstance(item, str) or not item or len(item) > 2000 for item in value
        ):
            raise ProgramError(f"isolated native binding report {field} is invalid")
    digest = report.get("binding_sha256")
    if digest is not None and (not isinstance(digest, str) or not SHA256.fullmatch(digest)):
        raise ProgramError("isolated native binding report digest is invalid")
    if not isinstance(report.get("release_ready"), bool):
        raise ProgramError("isolated native binding report release_ready is invalid")
    errors = report["integrity_errors"]
    blocks = report["authority_blocks"]
    expected_code = 1 if errors else (2 if blocks else 0)
    if completed.returncode != expected_code:
        raise ProgramError("isolated native binding report exit code contradicts its state")
    if report["release_ready"] != (not errors and not blocks):
        raise ProgramError("isolated native binding report release_ready contradicts its state")
    return report


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ProgramError(f"missing JSON file: {path.relative_to(ROOT)}") from exc
    except json.JSONDecodeError as exc:
        raise ProgramError(f"invalid JSON in {path.relative_to(ROOT)}: {exc}") from exc


def packages_doc() -> dict[str, Any]:
    doc = load_json(PACKAGES_PATH)
    if not isinstance(doc, dict) or not isinstance(doc.get("packages"), list):
        raise ProgramError("work_packages.json must contain a packages array")
    return doc


def package_index() -> dict[str, dict[str, Any]]:
    items = packages_doc()["packages"]
    result: dict[str, dict[str, Any]] = {}
    for package in items:
        if not isinstance(package, dict) or not isinstance(package.get("id"), str):
            raise ProgramError("every package must be an object with a string id")
        if package["id"] in result:
            raise ProgramError(f"duplicate package id: {package['id']}")
        result[package["id"]] = package
    return result


def package_owner(package: dict[str, Any]) -> Any:
    return package.get("owner_role", package.get("owner"))


def package_checker(package: dict[str, Any]) -> Any:
    return package.get("checker_role", package.get("checker"))


def _valid_relative_path(value: str, *, allow_glob: bool = False) -> bool:
    if not value or "\x00" in value or "\\" in value or value.startswith(("/", "~")):
        return False
    if not allow_glob and any(char in value for char in "*?["):
        return False
    parts = PurePosixPath(value).parts
    return bool(parts) and all(part not in {"", ".", ".."} for part in parts)


def _scope(repository: str, root: str, glob: str) -> dict[str, str]:
    return {"repository": repository, "root": root, "glob": glob}


def package_write_scopes(package: dict[str, Any]) -> list[dict[str, str]]:
    """Return repository-qualified scopes, translating v1 paths conservatively."""
    scopes = package.get("write_scopes")
    if isinstance(scopes, list):
        return [item for item in scopes if isinstance(item, dict)]

    legacy = package.get("allowed_write_paths", [])
    result: list[dict[str, str]] = []
    for raw in legacy if isinstance(legacy, list) else []:
        if not isinstance(raw, str):
            continue
        if ":" in raw:
            prefix, rest = raw.split(":", 1)
            if prefix in {"LIM", "BildingBlocks"}:
                result.append(_scope(prefix, ".", rest))
                continue
            if prefix == "integration":
                result.append(_scope("workroom", "integration", rest))
                continue
        room = package.get("room")
        project = package.get("project")
        if room in {"program", "frontier"}:
            repository, root = "workroom", "."
        elif project in {"LIM", "BildingBlocks"}:
            repository, root = project, "."
        elif room == "bridge" or raw.startswith("integration/"):
            repository, root = "workroom", "."
        else:
            repository, root = "workroom", "."
        result.append(_scope(repository, root, raw))
    return result


def _scope_pattern(scope: dict[str, Any]) -> str:
    root = scope.get("root", ".")
    glob = scope.get("glob", "")
    if root == ".":
        return glob
    return f"{str(root).rstrip('/')}/{str(glob).lstrip('/')}"


def _scope_errors(label: str, scopes: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(scopes, list) or not scopes:
        return [f"{label} must be a non-empty array"]
    for pos, scope in enumerate(scopes):
        if not isinstance(scope, dict):
            errors.append(f"{label}[{pos}] must be an object")
            continue
        unknown = set(scope) - {"repository", "root", "glob"}
        missing = {"repository", "root", "glob"} - set(scope)
        if unknown:
            errors.append(f"{label}[{pos}] unknown fields: {sorted(unknown)}")
        if missing:
            errors.append(f"{label}[{pos}] missing fields: {sorted(missing)}")
        repository = scope.get("repository")
        root = scope.get("root")
        glob = scope.get("glob")
        if repository not in KNOWN_REPOSITORIES:
            errors.append(f"{label}[{pos}] unknown repository {repository!r}")
        if not isinstance(root, str) or (root != "." and not _valid_relative_path(root)):
            errors.append(f"{label}[{pos}] has unsafe root {root!r}")
        if not isinstance(glob, str) or not _valid_relative_path(glob, allow_glob=True):
            errors.append(f"{label}[{pos}] has unsafe glob {glob!r}")
    return errors


def _path_matches_scope(path: str, scope: dict[str, Any]) -> bool:
    return _valid_relative_path(path) and fnmatch.fnmatchcase(path, _scope_pattern(scope))


def _static_prefix(pattern: str) -> str:
    first = len(pattern)
    for token in "*?[":
        pos = pattern.find(token)
        if pos >= 0:
            first = min(first, pos)
    return pattern[:first].rstrip("/")


def scopes_may_overlap(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if left.get("repository") != right.get("repository"):
        return False
    a = _scope_pattern(left)
    b = _scope_pattern(right)
    a_wild = any(char in a for char in "*?[")
    b_wild = any(char in b for char in "*?[")
    if not a_wild and not b_wild:
        return a == b
    if not a_wild:
        return fnmatch.fnmatchcase(a, b)
    if not b_wild:
        return fnmatch.fnmatchcase(b, a)
    ap = _static_prefix(a)
    bp = _static_prefix(b)
    return not ap or not bp or ap == bp or ap.startswith(bp + "/") or bp.startswith(ap + "/")


def _command_safety_error(argv: Any) -> str | None:
    if not isinstance(argv, list) or not argv or any(not isinstance(arg, str) or not arg for arg in argv):
        return "argv must be a non-empty string array"
    joined = " ".join(argv)
    if any(fragment in joined for fragment in FORBIDDEN_ARG_FRAGMENTS):
        return "shell metacharacters are forbidden"
    executable = Path(argv[0]).name.lower()
    if executable in FORBIDDEN_EXECUTABLES:
        return f"forbidden executable {argv[0]!r}"
    if executable in {"python", "python3", "node", "ruby", "perl"} and any(
        arg in {"-c", "-e", "--eval", "--print"} for arg in argv[1:]
    ):
        return f"inline code execution is forbidden for {argv[0]!r}"
    if executable == "git":
        if len(argv) < 2 or argv[1] not in {"rev-parse", "status", "diff", "cat-file", "merge-base", "show", "ls-tree"}:
            return f"mutating or network git command is forbidden: {argv[1:]!r}"
        if any(arg in FORBIDDEN_GIT_SUBCOMMANDS or arg == "--force" for arg in argv[1:]):
            return "mutating git argument is forbidden"
    if executable in {"npm", "npx", "pnpm", "yarn"}:
        subcommand = argv[1] if len(argv) > 1 else ""
        if subcommand in FORBIDDEN_NPM_SUBCOMMANDS or executable == "npx":
            return f"unsafe package-manager command is forbidden: {argv!r}"
    if any("://" in arg for arg in argv[1:]):
        return "network URL arguments are forbidden"
    return None


def _check_errors(label: str, check: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(check, dict):
        return [f"{label} must be an object"]
    allowed = {"id", "phase", "cwd", "argv", "expected_exit"}
    unknown = set(check) - allowed
    missing = allowed - set(check)
    if unknown:
        errors.append(f"{label} unknown fields: {sorted(unknown)}")
    if missing:
        errors.append(f"{label} missing fields: {sorted(missing)}")
    if not isinstance(check.get("id"), str) or not check.get("id"):
        errors.append(f"{label}.id must be a non-empty string")
    if check.get("phase") not in PHASES:
        errors.append(f"{label}.phase must be one of {list(PHASES)}")
    cwd = check.get("cwd")
    if cwd not in SAFE_CWD_TOKENS:
        errors.append(f"{label}.cwd is not an approved token: {cwd!r}")
    unsafe = _command_safety_error(check.get("argv"))
    if unsafe:
        errors.append(f"{label} unsafe command: {unsafe}")
    expected_exit = check.get("expected_exit")
    if not isinstance(expected_exit, int) or isinstance(expected_exit, bool) or not 0 <= expected_exit <= 255:
        errors.append(f"{label}.expected_exit must be an integer from 0 to 255")
    return errors


def package_checks(package: dict[str, Any]) -> list[dict[str, Any]]:
    check_ids = package.get("check_ids")
    if isinstance(check_ids, list):
        matrix = load_json(MATRIX_PATH)
        rows = matrix.get("checks", []) if isinstance(matrix, dict) else []
        index = {row.get("id"): row for row in rows if isinstance(row, dict) and isinstance(row.get("id"), str)}
        commands: list[dict[str, Any]] = []
        for check_id in check_ids:
            row = index.get(check_id)
            if not isinstance(row, dict):
                continue
            for command in row.get("commands", []):
                if isinstance(command, dict):
                    commands.append(command)
        return commands
    acceptance = package.get("acceptance")
    return [item for item in acceptance if isinstance(item, dict)] if isinstance(acceptance, list) else []


def _source_name(repository: str) -> str:
    return {"workroom": "frontier_run", "LIM": "lim", "BildingBlocks": "bildingblocks"}[repository]


def _sources() -> dict[str, Any]:
    doc = load_json(SOURCES_PATH)
    sources = doc.get("sources", {}) if isinstance(doc, dict) else {}
    return sources if isinstance(sources, dict) else {}


def _source_for_repository(repository: str) -> dict[str, Any] | None:
    source = _sources().get(_source_name(repository))
    return source if isinstance(source, dict) else None


def _git(repo: Path, *argv: str, binary: bool = False) -> bytes | str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *argv],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise ProgramError(f"git {' '.join(argv)} failed in {repo}: {detail}")
    return completed.stdout if binary else completed.stdout.decode("utf-8", errors="strict").strip()


def _repository_path(repository: str) -> Path | None:
    env_name = f"WORKROOM_REPO_{repository.upper()}"
    configured = os.environ.get(env_name)
    if configured:
        return Path(configured).expanduser().resolve()
    source = _source_for_repository(repository)
    if source and isinstance(source.get("checkout_path"), str):
        return Path(source["checkout_path"]).expanduser().resolve()
    if repository == "workroom":
        try:
            return Path(str(_git(ROOT, "rev-parse", "--show-toplevel"))).resolve()
        except ProgramError:
            return None
    return None


def _repository_git_prefix(repository: str, checkout: Path) -> str:
    """Return the Git-relative prefix used by packet-relative workroom scopes."""
    if repository != "workroom":
        return ""
    try:
        relative = ROOT.resolve().relative_to(checkout.resolve())
    except ValueError:
        source = _source_for_repository("workroom") or {}
        declared = source.get("publication_path")
        if not isinstance(declared, str) or not _valid_relative_path(declared):
            raise ProgramError("workroom publication_path is unavailable or unsafe")
        return declared
    actual = "" if relative == Path(".") else relative.as_posix()
    if actual and not _valid_relative_path(actual):
        raise ProgramError("derived workroom Git prefix is unsafe")
    declared = (_source_for_repository("workroom") or {}).get("publication_path")
    if actual and isinstance(declared, str) and declared != actual:
        raise ProgramError(
            f"workroom publication_path {declared!r} does not match derived Git prefix {actual!r}"
        )
    return actual


def _scope_path_from_git_path(repository: str, path: str, git_prefix: str = "") -> str | None:
    """Translate a repository-relative Git path to a package-scope-relative path."""
    if not _valid_relative_path(path):
        return None
    if repository != "workroom" or not git_prefix:
        return path
    path_parts = PurePosixPath(path).parts
    prefix_parts = PurePosixPath(git_prefix).parts
    if path_parts[:len(prefix_parts)] != prefix_parts:
        return None
    relative_parts = path_parts[len(prefix_parts):]
    if not relative_parts:
        return None
    relative = PurePosixPath(*relative_parts).as_posix()
    return relative if _valid_relative_path(relative) else None


def _normalize_repository_url(url: str) -> str:
    value = url.strip().removesuffix(".git").rstrip("/")
    match = re.match(r"git@github\.com:(.+)$", value)
    if match:
        return f"https://github.com/{match.group(1)}".lower()
    return value.lower()


def lint() -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    for rel in ROOT_REQUIRED:
        if not (ROOT / rel).is_file():
            errors.append(f"missing required file: {rel}")

    try:
        pdoc = packages_doc()
        packages = package_index()
    except ProgramError as exc:
        return [str(exc)], warnings

    room_defs = pdoc.get("rooms")
    if not isinstance(room_defs, list) or not room_defs:
        errors.append("work_packages.json must define rooms")
        room_defs = []

    rooms: dict[str, str] = {}
    for room in room_defs:
        if not isinstance(room, dict) or not isinstance(room.get("id"), str) or not isinstance(room.get("path"), str):
            errors.append(f"invalid room definition: {room!r}")
            continue
        if room["id"] in rooms:
            errors.append(f"duplicate room id: {room['id']}")
        rooms[room["id"]] = room["path"]
        for rel in ROOM_REQUIRED:
            path = ROOT / room["path"] / rel
            if not path.is_file():
                errors.append(f"room {room['id']} missing {rel}")

    allowed_statuses = {"blocked", "queued", "ready", "in_progress", "ready_for_check", "passed", "failed", "abstained", "human_deferred"}
    allowed_tiers = {"frontier", "lower", "mixed", "human"}
    allowed_risks = {"blocker", "high", "medium", "low"}

    if pdoc.get("schema_version") != "2.0":
        warnings.append("work_packages.json is legacy schema; migrate to repository-qualified v2 scopes/check IDs")

    for name in ("frozen_scopes", "forbidden_scopes"):
        value = pdoc.get(name, [])
        if not isinstance(value, list):
            errors.append(f"work_packages.json {name} must be an array")
        elif value:
            errors.extend(_scope_errors(f"work_packages.json {name}", value))

    for package_id, package in packages.items():
        if not ID.match(package_id):
            errors.append(f"invalid package id format: {package_id}")
        for field in ("room", "repository", "title", "tier", "risk"):
            if not isinstance(package.get(field), str) or not package[field].strip():
                errors.append(f"{package_id}: missing/invalid {field}")
        owner = package_owner(package)
        checker = package_checker(package)
        if not isinstance(owner, str) or not owner.strip():
            errors.append(f"{package_id}: missing/invalid owner_role")
        if not isinstance(checker, str) or not checker.strip():
            errors.append(f"{package_id}: missing/invalid checker_role")
        if package.get("room") not in rooms:
            errors.append(f"{package_id}: unknown room {package.get('room')!r}")
        if package.get("tier") not in allowed_tiers:
            errors.append(f"{package_id}: invalid tier {package.get('tier')!r}")
        if package.get("risk") not in allowed_risks:
            errors.append(f"{package_id}: invalid risk {package.get('risk')!r}")
        if "status" in package and package.get("status") not in allowed_statuses:
            errors.append(f"{package_id}: invalid status {package.get('status')!r}")
        if owner == checker:
            errors.append(f"{package_id}: owner and checker must differ")

        decisions = package.get("required_decisions", [])
        if not isinstance(decisions, list) or any(not isinstance(item, str) or not item for item in decisions):
            errors.append(f"{package_id}: required_decisions must be a string array")

        deps = package.get("depends_on")
        if not isinstance(deps, list) or any(not isinstance(x, str) for x in deps):
            errors.append(f"{package_id}: depends_on must be a string array")
        else:
            for dep in deps:
                if dep not in packages:
                    errors.append(f"{package_id}: dangling dependency {dep}")
                if dep == package_id:
                    errors.append(f"{package_id}: self dependency")

        scopes = package_write_scopes(package)
        errors.extend(_scope_errors(f"{package_id}: write_scopes", scopes))

        try:
            checks = package_checks(package)
        except ProgramError as exc:
            errors.append(f"{package_id}: cannot resolve checks: {exc}")
            checks = []
        if not checks:
            errors.append(f"{package_id}: at least one acceptance command is required")
        seen_check_ids: set[str] = set()
        seen_phases: set[str] = set()
        for pos, check in enumerate(checks):
            errors.extend(_check_errors(f"{package_id}: check[{pos}]", check))
            check_id = check.get("id") if isinstance(check, dict) else None
            if isinstance(check_id, str):
                if check_id in seen_check_ids:
                    errors.append(f"{package_id}: duplicate check id {check_id}")
                seen_check_ids.add(check_id)
            if isinstance(check, dict) and check.get("phase") in PHASES:
                seen_phases.add(check["phase"])
        missing_phases = set(PHASES) - seen_phases
        if missing_phases:
            errors.append(f"{package_id}: missing required evidence phases {sorted(missing_phases)}")

        if package.get("tier") == "frontier" and package_id != "F-LOCK":
            expected = ("python3", "scripts/verify_program.py", "frontier-review-status", package_id)
            if expected not in {tuple(item.get("argv", [])) for item in checks}:
                errors.append(f"{package_id}: frontier package must use individual frontier-review-status")
        if package_id == "F-LOCK":
            if ("python3", "scripts/verify_program.py", "frontier-status") not in {
                tuple(item.get("argv", [])) for item in checks
            }:
                errors.append("F-LOCK: must run global frontier-status")

        if package.get("risk") == "blocker" and package.get("tier") in {"lower", "mixed"}:
            if checker not in {"frontier-judge", "security-checker", "independent-checker"}:
                errors.append(f"{package_id}: blocker execution lacks an approved independent checker")

    # Dependency cycle check.
    state: dict[str, int] = {}
    trail: list[str] = []

    def visit(node: str) -> None:
        mark = state.get(node, 0)
        if mark == 2:
            return
        if mark == 1:
            cycle = " -> ".join(trail + [node])
            errors.append(f"dependency cycle: {cycle}")
            return
        state[node] = 1
        trail.append(node)
        for dep in packages[node].get("depends_on", []):
            if dep in packages:
                visit(dep)
        trail.pop()
        state[node] = 2

    for package_id in packages:
        visit(package_id)

    def depends_transitively(node: str, target: str, seen: set[str] | None = None) -> bool:
        seen = set() if seen is None else seen
        if node in seen:
            return False
        seen.add(node)
        deps = packages.get(node, {}).get("depends_on", [])
        return target in deps or any(
            dep in packages and depends_transitively(dep, target, seen)
            for dep in deps
        )

    # A dependency edge is the serialization primitive. Any unordered overlap is a
    # router bug, not a run-time judgment delegated to a model.
    package_ids = list(packages)
    for pos, left_id in enumerate(package_ids):
        left = packages[left_id]
        for right_id in package_ids[pos + 1:]:
            if depends_transitively(left_id, right_id) or depends_transitively(right_id, left_id):
                continue
            right = packages[right_id]
            collisions = {
                (a.get("repository"), _scope_pattern(a), _scope_pattern(b))
                for a in package_write_scopes(left)
                for b in package_write_scopes(right)
                if scopes_may_overlap(a, b)
            }
            for repository, left_pattern, right_pattern in sorted(collisions):
                errors.append(
                    f"unordered write-scope overlap: {left_id} {repository}:{left_pattern} <> "
                    f"{right_id} {repository}:{right_pattern}"
                )

    frozen_scopes = pdoc.get("frozen_scopes", []) if isinstance(pdoc.get("frozen_scopes", []), list) else []
    forbidden_scopes = pdoc.get("forbidden_scopes", []) if isinstance(pdoc.get("forbidden_scopes", []), list) else []
    for package_id, package in packages.items():
        for scope in package_write_scopes(package):
            for forbidden in forbidden_scopes:
                if isinstance(forbidden, dict) and scopes_may_overlap(scope, forbidden):
                    errors.append(f"{package_id}: write scope overlaps forbidden scope {_scope_pattern(forbidden)}")
            if package.get("tier") != "frontier" and package_id != "F-LOCK":
                for frozen in frozen_scopes:
                    if isinstance(frozen, dict) and scopes_may_overlap(scope, frozen):
                        errors.append(f"{package_id}: write scope overlaps frozen scope {_scope_pattern(frozen)}")

    # Lower-tier source work must descend from a frontier design lock, except repo-truth/release work.
    def has_frontier_ancestor(package_id: str, seen: set[str] | None = None) -> bool:
        seen = set() if seen is None else seen
        if package_id in seen:
            return False
        seen.add(package_id)
        package = packages[package_id]
        for dep in package.get("depends_on", []):
            if dep not in packages:
                continue
            if packages[dep].get("tier") == "frontier":
                return True
            if has_frontier_ancestor(dep, seen):
                return True
        return False

    for package_id, package in packages.items():
        if package.get("tier") in {"lower", "mixed"} and not package_id.startswith(("R-", "REL-")):
            if not has_frontier_ancestor(package_id):
                errors.append(f"{package_id}: lower-tier source work has no frontier design-lock ancestor")

    # Finding coverage.
    try:
        findings_doc = load_json(FINDINGS_PATH)
        findings = findings_doc.get("findings", [])
        if not isinstance(findings, list) or not findings:
            errors.append("review-findings.json must contain findings")
        else:
            seen_findings: set[str] = set()
            for finding in findings:
                if not isinstance(finding, dict) or not isinstance(finding.get("id"), str):
                    errors.append(f"invalid finding: {finding!r}")
                    continue
                if finding["id"] in seen_findings:
                    errors.append(f"duplicate finding id: {finding['id']}")
                seen_findings.add(finding["id"])
                coverage = finding.get("packages")
                if not isinstance(coverage, list) or not coverage:
                    errors.append(f"{finding['id']}: no package coverage")
                else:
                    for package_id in coverage:
                        if package_id not in packages:
                            errors.append(f"{finding['id']}: unknown package {package_id}")
    except ProgramError as exc:
        errors.append(str(exc))

    # Frontier matrix/reviews JSON shape.
    try:
        matrix = load_json(MATRIX_PATH)
        if matrix.get("schema_version") != "2.0":
            errors.append("frontier acceptance matrix schema_version must be 2.0")
        if matrix.get("status") not in {"provisional", "frozen"}:
            errors.append("frontier acceptance matrix status must be provisional or frozen")
        if not isinstance(matrix.get("checks"), list) or not matrix["checks"]:
            errors.append("frontier acceptance matrix has no checks")
        else:
            matrix_ids: set[str] = set()
            matrix_owners: list[str] = []
            for pos, row in enumerate(matrix["checks"]):
                if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                    errors.append(f"frontier acceptance matrix check[{pos}] has no string id")
                    continue
                expected_fields = {
                    "id", "owner_package", "checker", "claim", "runner_adapter",
                    "oracle_artifacts", "commands",
                }
                if set(row) != expected_fields:
                    errors.append(
                        f"matrix check {row['id']} fields must be exactly {sorted(expected_fields)}"
                    )
                if row["id"] in matrix_ids:
                    errors.append(f"duplicate matrix check id: {row['id']}")
                matrix_ids.add(row["id"])
                owner_package = row.get("owner_package")
                if owner_package not in packages:
                    errors.append(f"matrix check {row['id']} has unknown owner_package {owner_package!r}")
                else:
                    matrix_owners.append(owner_package)
                    if row.get("checker") != package_checker(packages[owner_package]):
                        errors.append(f"matrix check {row['id']} checker does not match package assignment")
                if not isinstance(row.get("claim"), str) or not row["claim"].strip():
                    errors.append(f"matrix check {row['id']} claim must be non-empty")
                adapter = row.get("runner_adapter")
                if adapter != "OPEN" and (
                    not isinstance(adapter, str)
                    or not _valid_relative_path(adapter)
                    or not adapter.startswith("frontier/runners/")
                ):
                    errors.append(f"matrix check {row['id']} runner_adapter is unsafe")
                if matrix.get("status") == "frozen" and adapter == "OPEN":
                    errors.append(f"matrix check {row['id']} has an OPEN runner adapter in a frozen matrix")

                artifacts = row.get("oracle_artifacts")
                if not isinstance(artifacts, list) or not artifacts:
                    errors.append(f"matrix check {row['id']} has no oracle artifacts")
                else:
                    for artifact_pos, artifact in enumerate(artifacts):
                        label = f"matrix {row['id']} oracle_artifacts[{artifact_pos}]"
                        if not isinstance(artifact, dict) or set(artifact) != {"path", "sha256"}:
                            errors.append(f"{label} must contain exactly path/sha256")
                            continue
                        rel = artifact.get("path")
                        digest = artifact.get("sha256")
                        if not isinstance(rel, str) or not _valid_relative_path(rel):
                            errors.append(f"{label} path is unsafe")
                            continue
                        path = ROOT / rel
                        if path.is_symlink() or not path.is_file():
                            errors.append(f"{label} file is missing or symlinked")
                            continue
                        actual = hashlib.sha256(path.read_bytes()).hexdigest()
                        if not isinstance(digest, str) or not hmac.compare_digest(actual, digest):
                            errors.append(f"{label} digest mismatch")
                commands = row.get("commands")
                if not isinstance(commands, list) or not commands:
                    errors.append(f"matrix check {row['id']} has no executable commands")
                else:
                    phases: set[str] = set()
                    for command_pos, command in enumerate(commands):
                        errors.extend(_check_errors(f"matrix {row['id']} command[{command_pos}]", command))
                        if isinstance(command, dict) and command.get("phase") in PHASES:
                            phases.add(command["phase"])
                    missing = set(PHASES) - phases
                    if missing:
                        errors.append(f"matrix check {row['id']} missing phases {sorted(missing)}")

            all_check_ids: list[str] = []
            for package_id, package in packages.items():
                check_ids = package.get("check_ids")
                if not isinstance(check_ids, list) or not check_ids or any(
                    not isinstance(check_id, str) for check_id in check_ids
                ):
                    errors.append(f"{package_id}: check_ids must be a non-empty string array")
                    continue
                all_check_ids.extend(check_ids)
                for check_id in check_ids:
                    rows = [row for row in matrix["checks"] if isinstance(row, dict) and row.get("id") == check_id]
                    if len(rows) != 1:
                        errors.append(f"{package_id}: check_id {check_id!r} does not resolve exactly once")
                    elif rows[0].get("owner_package") != package_id:
                        errors.append(f"{package_id}: check_id {check_id!r} belongs to another package")
            if set(all_check_ids) != matrix_ids or len(all_check_ids) != len(matrix_ids):
                errors.append("matrix checks and package check_ids must form an exact one-to-one registry")
            for package_id in packages:
                if matrix_owners.count(package_id) != 1:
                    errors.append(f"{package_id}: must own exactly one matrix row")
        reviews = load_json(REVIEWS_PATH)
        review_ids = {item.get("package_id") for item in reviews.get("reviews", []) if isinstance(item, dict)}
        expected_frontier = {pid for pid, p in packages.items() if p.get("tier") == "frontier" and pid != "F-LOCK"}
        if review_ids != expected_frontier:
            errors.append(f"frontier review rows mismatch: expected {sorted(expected_frontier)}, got {sorted(x for x in review_ids if isinstance(x, str))}")
    except ProgramError as exc:
        errors.append(str(exc))

    # Open source pins are warnings during setup, blockers during frontier-status.
    try:
        sources = load_json(SOURCES_PATH).get("sources", {})
        for name, source in sources.items():
            if not isinstance(source, dict):
                errors.append(f"sources.lock.json: {name} must be an object")
                continue
            if source.get("reviewed_sha") == "OPEN":
                warnings.append(f"source pin open: {name}")
            elif not isinstance(source.get("reviewed_sha"), str) or not SHA40.match(source["reviewed_sha"]):
                errors.append(f"sources.lock.json: {name}.reviewed_sha must be OPEN or 40-hex")
            repository = source.get("repository")
            if repository != "OPEN" and (not isinstance(repository, str) or not repository.strip()):
                errors.append(f"sources.lock.json: {name}.repository must be OPEN or a non-empty URL")
    except ProgramError as exc:
        errors.append(str(exc))

    required_decisions = {
        decision
        for package in packages.values()
        for decision in package.get("required_decisions", [])
        if isinstance(decision, str)
    }
    if required_decisions:
        if not DECISIONS_PATH.is_file():
            errors.append("packages require decisions but control/decisions.json is missing")
        else:
            try:
                decisions_doc = load_json(DECISIONS_PATH)
                decision_ids = {
                    item.get("id")
                    for item in decisions_doc.get("decisions", [])
                    if isinstance(item, dict) and isinstance(item.get("id"), str)
                }
                rows = decisions_doc.get("decisions", [])
                if not isinstance(rows, list):
                    errors.append("control/decisions.json decisions must be an array")
                    rows = []
                seen_decisions: set[str] = set()
                expected_decision_fields = {
                    "id", "status", "authorized_by", "packages",
                    "evidence_path", "evidence_sha256",
                }
                for pos, decision in enumerate(rows):
                    if not isinstance(decision, dict) or set(decision) != expected_decision_fields:
                        errors.append(
                            f"decision[{pos}] fields must be exactly {sorted(expected_decision_fields)}"
                        )
                        continue
                    decision_id = decision.get("id")
                    if not isinstance(decision_id, str) or not decision_id:
                        errors.append(f"decision[{pos}] id must be non-empty")
                    elif decision_id in seen_decisions:
                        errors.append(f"duplicate decision id: {decision_id}")
                    else:
                        seen_decisions.add(decision_id)
                    if decision.get("status") not in {"open", "approved", "rejected", "expired"}:
                        errors.append(f"decision {decision_id}: invalid status")
                    covered = decision.get("packages")
                    if not isinstance(covered, list) or not covered or any(
                        package_id != "*" and package_id not in packages for package_id in covered
                    ):
                        errors.append(f"decision {decision_id}: packages must name known packages or *")
                    if decision.get("status") == "approved":
                        if not isinstance(decision.get("authorized_by"), str) or not decision["authorized_by"]:
                            errors.append(f"decision {decision_id}: approved decision lacks authorized_by")
                        rel = decision.get("evidence_path")
                        digest = decision.get("evidence_sha256")
                        if not isinstance(rel, str) or not _valid_relative_path(rel):
                            errors.append(f"decision {decision_id}: approved evidence_path is unsafe")
                        else:
                            path = ROOT / rel
                            if path.is_symlink() or not path.is_file():
                                errors.append(f"decision {decision_id}: approved evidence is missing or symlinked")
                            elif not isinstance(digest, str) or not hmac.compare_digest(
                                hashlib.sha256(path.read_bytes()).hexdigest(), digest
                            ):
                                errors.append(f"decision {decision_id}: approved evidence digest mismatch")
                    elif any(decision.get(field) is not None for field in ("authorized_by", "evidence_path", "evidence_sha256")):
                        errors.append(f"decision {decision_id}: non-approved decision must not carry authorization evidence")
                missing = required_decisions - decision_ids
                if missing:
                    errors.append(f"required decision IDs missing from ledger: {sorted(missing)}")
            except ProgramError as exc:
                errors.append(str(exc))

    return errors, warnings


def print_lint() -> int:
    errors, warnings = lint()
    for warning in warnings:
        print(f"WARN  {warning}")
    for error in errors:
        print(f"ERROR {error}")
    if errors:
        print(f"FAIL room lint: {len(errors)} error(s), {len(warnings)} warning(s)")
        return 1
    package_count = len(package_index())
    finding_count = len(load_json(FINDINGS_PATH)["findings"])
    room_count = len(packages_doc()["rooms"])
    print(f"PASS room lint: {room_count} rooms, {package_count} packages, {finding_count} findings, {len(warnings)} open source pin(s)")
    return 0


def _pinned_source_shas() -> tuple[dict[str, str], list[str]]:
    pinned: dict[str, str] = {}
    pending: list[str] = []
    for name, source in _sources().items():
        sha = source.get("reviewed_sha") if isinstance(source, dict) else None
        repository = source.get("repository") if isinstance(source, dict) else None
        if not isinstance(sha, str) or not SHA40.match(sha):
            pending.append(f"source {name} is not pinned to a 40-hex SHA")
        else:
            pinned[name] = sha
        if not isinstance(repository, str) or repository == "OPEN" or not repository.strip():
            pending.append(f"source {name} repository URL is not pinned")
    return pinned, pending


def _frontier_review_pending(package_id: str) -> list[str]:
    pending: list[str] = []
    pinned, source_pending = _pinned_source_shas()
    pending.extend(source_pending)
    reviews = load_json(REVIEWS_PATH)
    rows = [
        item for item in reviews.get("reviews", [])
        if isinstance(item, dict) and item.get("package_id") == package_id
    ]
    if len(rows) != 1:
        pending.append(f"{package_id} must have exactly one frontier review row")
        return pending
    review = rows[0]
    architect = review.get("architect")
    checker = review.get("checker")
    architect_family = review.get("architect_model_family")
    checker_family = review.get("checker_model_family")
    if review.get("verdict") != "PASS":
        pending.append(f"{package_id} review verdict is {review.get('verdict')!r}")
    if not isinstance(architect, str) or not architect:
        pending.append(f"{package_id} architect identity missing")
    if not isinstance(checker, str) or not checker:
        pending.append(f"{package_id} checker identity missing")
    if architect and architect == checker:
        pending.append(f"{package_id} architect equals checker")
    if not isinstance(architect_family, str) or not architect_family:
        pending.append(f"{package_id} architect model family missing")
    if not isinstance(checker_family, str) or not checker_family:
        pending.append(f"{package_id} checker model family missing")
    if architect_family and architect_family == checker_family:
        pending.append(f"{package_id} architect and checker model families match")
    if review.get("source_shas") != pinned:
        pending.append(f"{package_id} review source_shas do not equal source lock")

    evidence = review.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        pending.append(f"{package_id} review evidence missing")
    else:
        for pos, artifact in enumerate(evidence):
            if not isinstance(artifact, dict) or set(artifact) != {"kind", "path", "sha256"}:
                pending.append(f"{package_id} evidence[{pos}] must contain exactly kind/path/sha256")
                continue
            rel = artifact.get("path")
            digest = artifact.get("sha256")
            if not isinstance(rel, str) or not _valid_relative_path(rel):
                pending.append(f"{package_id} evidence[{pos}] path is unsafe")
                continue
            path = ROOT / rel
            if path.is_symlink() or not path.is_file():
                pending.append(f"{package_id} evidence[{pos}] file is missing or a symlink")
                continue
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if not isinstance(digest, str) or not hmac.compare_digest(actual, digest):
                pending.append(f"{package_id} evidence[{pos}] digest mismatch")
    return pending


def frontier_review_status(package_id: str) -> int:
    package = package_index().get(package_id)
    if package is None or package.get("tier") != "frontier" or package_id == "F-LOCK":
        print(f"ERROR {package_id} is not an individual frontier package")
        return 1
    pending = _frontier_review_pending(package_id)
    if pending:
        for item in pending:
            print(f"PENDING {item}")
        print(f"BLOCKED frontier review {package_id}: {len(pending)} item(s)")
        return 2
    print(f"PASS frontier review {package_id}")
    return 0


def frontier_status() -> int:
    pending: list[str] = []
    errors, _warnings = lint()
    pending.extend(f"room lint: {error}" for error in errors)
    _pinned, source_pending = _pinned_source_shas()
    pending.extend(source_pending)

    matrix = load_json(MATRIX_PATH)
    if matrix.get("status") != "frozen":
        pending.append("frontier acceptance matrix is not frozen")
    reviews = load_json(REVIEWS_PATH)
    if reviews.get("source_state") != "PINNED":
        pending.append("frontier reviews are not tied to pinned sources")
    frontier_ids = [
        package_id for package_id, package in package_index().items()
        if package.get("tier") == "frontier" and package_id != "F-LOCK"
    ]
    for package_id in frontier_ids:
        pending.extend(_frontier_review_pending(package_id))

    if pending:
        for item in dict.fromkeys(pending):
            print(f"PENDING {item}")
        print(f"BLOCKED frontier design lock: {len(set(pending))} item(s)")
        return 2
    print("PASS frontier design lock")
    return 0


def linked_findings(package_id: str) -> list[dict[str, Any]]:
    result = []
    for finding in load_json(FINDINGS_PATH).get("findings", []):
        if isinstance(finding, dict) and package_id in finding.get("packages", []):
            result.append(finding)
    return result


def render_packet(package_id: str, role: str, *, preview: bool = False) -> int:
    packages = package_index()
    if package_id not in packages:
        print(f"unknown package: {package_id}", file=sys.stderr)
        return 1
    if role not in {"worker", "checker"}:
        print("role must be worker or checker", file=sys.stderr)
        return 1
    if not preview:
        blocks = _readiness_blocks(package_id)
        if blocks:
            for block in blocks:
                print(f"BLOCKED {block}")
            print("No execution packet released. Use --preview only for design review.")
            return 2
    package = packages[package_id]
    title = "Worker" if role == "worker" else "Independent checker"
    print(f"# {title} packet — {package_id}: {package['title']}\n")
    if preview:
        print("**PREVIEW ONLY:** this is not a released execution packet; readiness controls remain unsatisfied.\n")
    if role == "worker":
        print("**Role:** DOER. You may return only `READY_FOR_CHECK`; you cannot certify this work.\n")
    else:
        print("**Role:** INDEPENDENT JUDGE. Do not edit or repair the candidate.\n")
    print(f"- Repository lane: `{package['repository']}`")
    print(f"- Room: `{package['room']}`")
    print(f"- Tier: `{package['tier']}`")
    print(f"- Risk: `{package['risk']}`")
    print(f"- Worker role: `{package_owner(package)}`")
    print(f"- Checker role: `{package_checker(package)}`")
    print(f"- Dependencies: {', '.join(f'`{d}`' for d in package.get('depends_on', [])) or 'none'}")
    print(f"- Required human decisions: {', '.join(f'`{d}`' for d in package.get('required_decisions', [])) or 'none'}")
    print("- Base SHA: copy the pinned 40-hex SHA from `04_INPUTS/sources.lock.json`; stop if absent or mismatched.\n")

    findings = linked_findings(package_id)
    if findings:
        print("## Findings this package closes\n")
        for finding in findings:
            refs = ", ".join(f"`{r}`" for r in finding.get("source_refs", []))
            print(f"- **{finding['id']} ({finding['severity']}):** {finding['summary']} — {refs}")
        print()

    print("## Allowed writes\n")
    for scope in package_write_scopes(package):
        print(f"- `{scope['repository']}:{_scope_pattern(scope)}`")
    print("\nEverything else is read-only. Frontier contracts, room constraints, adversarial fixtures, and accepted oracles are frozen.\n")

    print("## Acceptance commands\n")
    for check in package_checks(package):
        command = " ".join(check["argv"])
        print(
            f"- `{check['id']}` [{check['phase']}] in `{check['cwd']}`: "
            f"`{command}` → expected exit `{check['expected_exit']}`"
        )
    print()

    if role == "worker":
        print("## Procedure\n")
        print("1. Confirm the pinned base SHA and passing dependency receipts.")
        print("2. Add the failing regression case before or with the implementation; do not weaken an oracle.")
        print("3. Modify only allowed paths and keep the branch green at every stop.")
        print("4. Run the required commands as argument arrays, record outputs/digests, and commit a clean candidate.")
        print("5. Emit a worker receipt and end with `READY_FOR_CHECK`, candidate SHA, and receipt path.\n")
    else:
        print("## Procedure\n")
        print("1. Confirm your actor differs from the doer; critical work also requires a different frontier model family.")
        print("2. Use a fresh disposable checkout at the exact candidate SHA.")
        print("3. Reject out-of-scope changes or changed frozen artifacts.")
        print("4. Reproduce baseline-red, good controls, bad canaries, candidate-green, and the full listed commands.")
        print("5. Emit a checker receipt with exactly `PASS`, `FAIL`, or `ABSTAIN`; do not fix the candidate.\n")

    print("## Stop and escalate\n")
    print("Stop if the base SHA differs, a dependency lacks a passing receipt, the oracle is ambiguous, a required change escapes allowed paths, a frozen seam must change, or a human-reserved decision is reached. Append the block to the room log and root `_AUTH_QUEUE.md`.\n")
    print("Do not merge, release, deploy, change visibility, execute generated automation, spend unapproved compute, or publish private/licensed data.")
    return 0


RECEIPT_COMMON_FIELDS = {
    "schema_version", "package_id", "role", "actor_id", "actor_role", "model_family",
    "repositories", "frozen_artifacts", "commands", "evidence_phases", "verdict",
    "blocks", "attestation",
}
RECEIPT_CHECKER_FIELDS = {
    "doer_actor_id", "doer_model_family", "independent_of_doer",
    "worker_receipt_path", "worker_receipt_sha256",
}
REPOSITORY_FIELDS = {
    "name", "repository", "base_sha", "candidate_sha", "changed_paths", "path_sha256",
}
COMMAND_FIELDS = {
    "check_id", "phase", "revision", "cwd", "argv", "expected_exit", "exit_code",
    "stdout_path", "stdout_sha256", "stderr_path", "stderr_sha256",
}


def _exact_fields(value: Any, label: str, expected: set[str]) -> list[str]:
    if not isinstance(value, dict):
        return [f"{label} must be an object"]
    errors: list[str] = []
    missing = expected - set(value)
    unknown = set(value) - expected
    if missing:
        errors.append(f"{label} missing fields: {sorted(missing)}")
    if unknown:
        errors.append(f"{label} unknown fields: {sorted(unknown)}")
    return errors


def _digest_ok(value: Any) -> bool:
    return isinstance(value, str) and bool(SHA256.match(value)) and len(set(value)) > 1


def _sha_ok(value: Any) -> bool:
    return isinstance(value, str) and bool(SHA40.match(value)) and len(set(value)) > 1


def _receipt_shape_errors(receipt: Any) -> list[str]:
    if not isinstance(receipt, dict):
        return ["receipt root must be an object"]
    role = receipt.get("role")
    expected = RECEIPT_COMMON_FIELDS | (RECEIPT_CHECKER_FIELDS if role == "checker" else set())
    errors = _exact_fields(receipt, "receipt", expected)
    if receipt.get("schema_version") != RECEIPT_SCHEMA_VERSION:
        errors.append(f"schema_version must be exactly {RECEIPT_SCHEMA_VERSION!r}")
    for field in ("package_id", "actor_id", "actor_role", "model_family"):
        if not isinstance(receipt.get(field), str) or not receipt[field].strip():
            errors.append(f"{field} must be a non-empty string")
    verdict = receipt.get("verdict")
    if role == "worker":
        if verdict != "READY_FOR_CHECK":
            errors.append("worker verdict must be READY_FOR_CHECK")
    elif role == "checker":
        if verdict not in {"PASS", "FAIL", "ABSTAIN"}:
            errors.append("checker verdict must be PASS, FAIL, or ABSTAIN")
        for field in ("doer_actor_id", "doer_model_family", "worker_receipt_path"):
            if not isinstance(receipt.get(field), str) or not receipt[field].strip():
                errors.append(f"{field} must be a non-empty string")
        if receipt.get("independent_of_doer") is not True:
            errors.append("checker must assert independent_of_doer=true")
        if not _digest_ok(receipt.get("worker_receipt_sha256")):
            errors.append("worker_receipt_sha256 must be a non-placeholder SHA-256")
    else:
        errors.append("role must be worker or checker")

    repositories = receipt.get("repositories")
    if not isinstance(repositories, list):
        errors.append("repositories must be an array")
    else:
        seen_names: set[str] = set()
        for pos, repository in enumerate(repositories):
            errors.extend(_exact_fields(repository, f"repositories[{pos}]", REPOSITORY_FIELDS))
            if not isinstance(repository, dict):
                continue
            name = repository.get("name")
            if name not in KNOWN_REPOSITORIES:
                errors.append(f"repositories[{pos}].name is invalid: {name!r}")
            elif name in seen_names:
                errors.append(f"duplicate repository entry {name}")
            else:
                seen_names.add(name)
            if not isinstance(repository.get("repository"), str) or not repository["repository"].strip():
                errors.append(f"repositories[{pos}].repository must be a non-empty string")
            for field in ("base_sha", "candidate_sha"):
                if not _sha_ok(repository.get(field)):
                    errors.append(f"repositories[{pos}].{field} must be a non-placeholder 40-hex SHA")
            if repository.get("base_sha") == repository.get("candidate_sha"):
                errors.append(f"repositories[{pos}] candidate_sha must differ from base_sha")
            changed = repository.get("changed_paths")
            hashes = repository.get("path_sha256")
            if not isinstance(changed, list) or any(not isinstance(path, str) or not _valid_relative_path(path) for path in changed):
                errors.append(f"repositories[{pos}].changed_paths must contain safe relative paths")
            elif len(changed) != len(set(changed)):
                errors.append(f"repositories[{pos}].changed_paths contains duplicates")
            if not isinstance(hashes, dict):
                errors.append(f"repositories[{pos}].path_sha256 must be an object")
            elif isinstance(changed, list) and set(hashes) != set(changed):
                errors.append(f"repositories[{pos}].path_sha256 keys must equal changed_paths")
            elif isinstance(hashes, dict):
                for path, digest in hashes.items():
                    if digest is not None and not _digest_ok(digest):
                        errors.append(f"repositories[{pos}].path_sha256[{path!r}] is invalid")

    artifacts = receipt.get("frozen_artifacts")
    if not isinstance(artifacts, list):
        errors.append("frozen_artifacts must be an array")
    else:
        for pos, artifact in enumerate(artifacts):
            errors.extend(_exact_fields(artifact, f"frozen_artifacts[{pos}]", {"path", "sha256"}))
            if not isinstance(artifact, dict):
                continue
            if not isinstance(artifact.get("path"), str) or not _valid_relative_path(artifact["path"]):
                errors.append(f"frozen_artifacts[{pos}].path is unsafe")
            if not _digest_ok(artifact.get("sha256")):
                errors.append(f"frozen_artifacts[{pos}].sha256 is invalid")

    commands = receipt.get("commands")
    if not isinstance(commands, list):
        errors.append("commands must be an array")
    else:
        seen_check_ids: set[str] = set()
        for pos, command in enumerate(commands):
            errors.extend(_exact_fields(command, f"commands[{pos}]", COMMAND_FIELDS))
            if not isinstance(command, dict):
                continue
            check_id = command.get("check_id")
            if not isinstance(check_id, str) or not check_id:
                errors.append(f"commands[{pos}].check_id must be a non-empty string")
            elif check_id in seen_check_ids:
                errors.append(f"duplicate command check_id {check_id}")
            else:
                seen_check_ids.add(check_id)
            if command.get("phase") not in PHASES:
                errors.append(f"commands[{pos}].phase is invalid")
            if command.get("revision") not in {"base", "candidate"}:
                errors.append(f"commands[{pos}].revision is invalid")
            if command.get("cwd") not in SAFE_CWD_TOKENS:
                errors.append(f"commands[{pos}].cwd is not an approved token")
            unsafe = _command_safety_error(command.get("argv"))
            if unsafe:
                errors.append(f"commands[{pos}] unsafe command: {unsafe}")
            for field in ("expected_exit", "exit_code"):
                value = command.get(field)
                if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 255:
                    errors.append(f"commands[{pos}].{field} must be an integer from 0 to 255")
            for path_field in ("stdout_path", "stderr_path"):
                value = command.get(path_field)
                if not isinstance(value, str) or not _valid_relative_path(value):
                    errors.append(f"commands[{pos}].{path_field} is unsafe")
            for digest_field in ("stdout_sha256", "stderr_sha256"):
                if not _digest_ok(command.get(digest_field)):
                    errors.append(f"commands[{pos}].{digest_field} is invalid")

    phases = receipt.get("evidence_phases")
    if not isinstance(phases, dict) or set(phases) != set(PHASES):
        errors.append(f"evidence_phases must contain exactly {list(PHASES)}")
    elif any(not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value) for value in phases.values()):
        errors.append("every evidence_phases value must be a string array")

    blocks = receipt.get("blocks")
    if not isinstance(blocks, list) or any(not isinstance(item, str) or not item.strip() for item in blocks):
        errors.append("blocks must be a string array")
    if verdict in {"READY_FOR_CHECK", "PASS"} and blocks:
        errors.append(f"{verdict} receipt cannot contain blocks")
    if verdict in {"FAIL", "ABSTAIN"} and not blocks:
        errors.append(f"{verdict} receipt must contain at least one block")

    attestation = receipt.get("attestation")
    if attestation is not None:
        errors.extend(_exact_fields(attestation, "attestation", {"algorithm", "key_id", "signature"}))
        if isinstance(attestation, dict):
            if attestation.get("algorithm") != "hmac-sha256":
                errors.append("attestation.algorithm must be hmac-sha256")
            if not isinstance(attestation.get("key_id"), str) or not attestation["key_id"]:
                errors.append("attestation.key_id must be a non-empty string")
            if not _digest_ok(attestation.get("signature")):
                errors.append("attestation.signature must be a non-placeholder SHA-256")
    return errors


def _safe_regular_file(path: Path, root: Path) -> tuple[Path | None, str | None]:
    if path.is_symlink() or not path.is_file():
        return None, f"{path} is not a regular non-symlink file"
    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(root.resolve(strict=True))
    except (OSError, ValueError):
        return None, f"{path} is outside the approved evidence root"
    return resolved, None


def _artifact_digest(receipt_dir: Path, relative: Any) -> tuple[str | None, str | None]:
    if not isinstance(relative, str) or not _valid_relative_path(relative):
        return None, f"unsafe artifact path {relative!r}"
    path = receipt_dir / relative
    resolved, error = _safe_regular_file(path, receipt_dir)
    if error:
        return None, error
    assert resolved is not None
    return hashlib.sha256(resolved.read_bytes()).hexdigest(), None


def _canonical_attestation_payload(receipt: dict[str, Any]) -> bytes:
    payload = copy.deepcopy(receipt)
    if isinstance(payload.get("attestation"), dict):
        payload["attestation"]["signature"] = ""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _attestation_errors(receipt: dict[str, Any]) -> list[str]:
    attestation = receipt.get("attestation")
    if not isinstance(attestation, dict):
        return ["trusted attestation is required; unsigned self-report cannot advance"]
    raw_keys = os.environ.get("WORKROOM_RECEIPT_KEYS_JSON")
    if not raw_keys:
        return ["trusted attestation verification is unavailable: WORKROOM_RECEIPT_KEYS_JSON is unset"]
    try:
        keys = json.loads(raw_keys)
    except json.JSONDecodeError:
        return ["WORKROOM_RECEIPT_KEYS_JSON is invalid JSON"]
    config = keys.get(attestation.get("key_id")) if isinstance(keys, dict) else None
    if not isinstance(config, dict):
        return [f"unknown attestation key_id {attestation.get('key_id')!r}"]
    required = {"secret", "actor_id", "actor_role", "model_family"}
    if set(config) != required or any(not isinstance(config.get(field), str) or not config[field] for field in required):
        return ["attestation key configuration must contain exactly secret/actor_id/actor_role/model_family"]
    if len(config["secret"]) < 32:
        return ["attestation secret must be at least 32 characters"]
    for field in ("actor_id", "actor_role", "model_family"):
        if receipt.get(field) != config[field]:
            return [f"attestation key identity does not match receipt {field}"]
    expected = hmac.new(
        config["secret"].encode("utf-8"),
        _canonical_attestation_payload(receipt),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, str(attestation.get("signature", ""))):
        return ["attestation signature mismatch"]
    return []


def _frozen_artifact_errors(receipt: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for artifact in receipt.get("frozen_artifacts", []):
        if not isinstance(artifact, dict) or not isinstance(artifact.get("path"), str):
            continue
        path = ROOT / artifact["path"]
        if path.is_symlink() or not path.is_file():
            errors.append(f"frozen artifact missing or symlinked: {artifact['path']}")
            continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if not hmac.compare_digest(actual, str(artifact.get("sha256", ""))):
            errors.append(f"frozen artifact digest mismatch: {artifact['path']}")
    return errors


def _git_path_digest(repo: Path, candidate_sha: str, path: str) -> str | None:
    completed = subprocess.run(
        ["git", "-C", str(repo), "show", f"{candidate_sha}:{path}"],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if completed.returncode != 0:
        return None
    return hashlib.sha256(completed.stdout).hexdigest()


def _repository_errors(receipt: dict[str, Any], package: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    rows = receipt.get("repositories", [])
    if not isinstance(rows, list):
        return errors
    expected_repositories = {scope.get("repository") for scope in package_write_scopes(package)}
    actual_repositories = {row.get("name") for row in rows if isinstance(row, dict)}
    if actual_repositories != expected_repositories:
        errors.append(
            f"repository entries must exactly match package scopes: expected {sorted(expected_repositories)}, "
            f"got {sorted(str(item) for item in actual_repositories)}"
        )
    pdoc = packages_doc()
    frozen = pdoc.get("frozen_scopes", []) if isinstance(pdoc.get("frozen_scopes", []), list) else []
    forbidden = pdoc.get("forbidden_scopes", []) if isinstance(pdoc.get("forbidden_scopes", []), list) else []
    for row in rows:
        if not isinstance(row, dict) or row.get("name") not in KNOWN_REPOSITORIES:
            continue
        name = row["name"]
        source = _source_for_repository(name)
        if source is None:
            errors.append(f"{name}: source lock entry missing")
            continue
        locked_sha = source.get("reviewed_sha")
        locked_url = source.get("repository")
        if not _sha_ok(locked_sha) or not isinstance(locked_url, str) or locked_url == "OPEN":
            errors.append(f"{name}: canonical source is not pinned; advancing receipt is unsupported")
            continue
        if row.get("base_sha") != locked_sha:
            errors.append(f"{name}: receipt base_sha does not equal source lock")
        if _normalize_repository_url(str(row.get("repository", ""))) != _normalize_repository_url(locked_url):
            errors.append(f"{name}: receipt repository URL does not equal source lock")
        checkout = _repository_path(name)
        if checkout is None or checkout.is_symlink() or not checkout.is_dir():
            errors.append(f"{name}: trusted checkout path is unavailable; set WORKROOM_REPO_{name.upper()}")
            continue
        try:
            origin = str(_git(checkout, "remote", "get-url", "origin"))
            if _normalize_repository_url(origin) != _normalize_repository_url(locked_url):
                errors.append(f"{name}: checkout origin does not equal source lock")
            candidate = str(row.get("candidate_sha", ""))
            base = str(row.get("base_sha", ""))
            _git(checkout, "cat-file", "-e", f"{base}^{{commit}}")
            _git(checkout, "cat-file", "-e", f"{candidate}^{{commit}}")
            ancestor = subprocess.run(
                ["git", "-C", str(checkout), "merge-base", "--is-ancestor", base, candidate],
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if ancestor.returncode != 0:
                errors.append(f"{name}: candidate is not descended from base")
            if str(_git(checkout, "rev-parse", "HEAD")) != candidate:
                errors.append(f"{name}: trusted checkout HEAD is not candidate_sha")
            if str(_git(checkout, "status", "--porcelain", "--untracked-files=all")):
                errors.append(f"{name}: trusted checkout is not clean")
            git_prefix = _repository_git_prefix(name, checkout)
            raw_changed = _git(
                checkout, "diff", "--name-only", "--diff-filter=ACDMRTUXB", "-z", f"{base}..{candidate}", binary=True
            )
            assert isinstance(raw_changed, bytes)
            derived = sorted(path.decode("utf-8", errors="strict") for path in raw_changed.split(b"\x00") if path)
            reported = sorted(row.get("changed_paths", [])) if isinstance(row.get("changed_paths"), list) else []
            if not derived:
                errors.append(f"{name}: candidate has no changed paths")
            if derived != reported:
                errors.append(f"{name}: reported changed_paths do not equal git diff")
            allowed = [scope for scope in package_write_scopes(package) if scope.get("repository") == name]
            for path in derived:
                scope_path = _scope_path_from_git_path(name, path, git_prefix)
                if scope_path is None:
                    errors.append(f"{name}: changed path is outside the published workroom root: {path}")
                elif not any(_path_matches_scope(scope_path, scope) for scope in allowed):
                    errors.append(f"{name}: out-of-scope changed path derived from git: {path}")
                if scope_path is not None and any(
                    isinstance(scope, dict)
                    and scope.get("repository") == name
                    and _path_matches_scope(scope_path, scope)
                    for scope in forbidden
                ):
                    errors.append(f"{name}: changed path is forbidden: {path}")
                if scope_path is not None and package.get("tier") != "frontier" and any(
                    isinstance(scope, dict)
                    and scope.get("repository") == name
                    and _path_matches_scope(scope_path, scope)
                    for scope in frozen
                ):
                    errors.append(f"{name}: changed path is frozen: {path}")
                actual_digest = _git_path_digest(checkout, candidate, path)
                reported_digest = row.get("path_sha256", {}).get(path) if isinstance(row.get("path_sha256"), dict) else None
                if actual_digest != reported_digest:
                    errors.append(f"{name}: candidate content digest mismatch for {path}")
        except (ProgramError, UnicodeDecodeError) as exc:
            errors.append(f"{name}: repository verification failed: {exc}")
    return errors


def _command_evidence_errors(receipt: dict[str, Any], package: dict[str, Any], receipt_dir: Path) -> list[str]:
    errors: list[str] = []
    try:
        expected_rows = package_checks(package)
    except ProgramError as exc:
        return [f"cannot resolve package checks: {exc}"]
    expected = {row.get("id"): row for row in expected_rows if isinstance(row.get("id"), str)}
    commands = receipt.get("commands", []) if isinstance(receipt.get("commands"), list) else []
    actual = {row.get("check_id"): row for row in commands if isinstance(row, dict)}
    advancing = receipt.get("verdict") in {"READY_FOR_CHECK", "PASS"}
    if advancing and set(actual) != set(expected):
        errors.append(f"advancing receipt command IDs must exactly match registry: expected {sorted(expected)}, got {sorted(str(x) for x in actual)}")
    for check_id, command in actual.items():
        spec = expected.get(check_id)
        if spec is None:
            errors.append(f"unregistered command evidence: {check_id!r}")
            continue
        for field in ("phase", "cwd", "argv", "expected_exit"):
            if command.get(field) != spec.get(field):
                errors.append(f"{check_id}: receipt {field} does not exactly match registry")
        expected_revision = "base" if spec.get("phase") == "baseline_red" else "candidate"
        if command.get("revision") != expected_revision:
            errors.append(f"{check_id}: revision must be {expected_revision}")
        if command.get("exit_code") != spec.get("expected_exit"):
            errors.append(f"{check_id}: actual exit_code does not equal expected_exit")
        for stream in ("stdout", "stderr"):
            digest, error = _artifact_digest(receipt_dir, command.get(f"{stream}_path"))
            if error:
                errors.append(f"{check_id}: {error}")
            elif not hmac.compare_digest(str(digest), str(command.get(f"{stream}_sha256", ""))):
                errors.append(f"{check_id}: {stream} artifact digest mismatch")

    phases = receipt.get("evidence_phases", {})
    if isinstance(phases, dict):
        for phase in PHASES:
            claimed = phases.get(phase, [])
            derived = sorted(
                str(row.get("check_id")) for row in commands
                if isinstance(row, dict) and row.get("phase") == phase
            )
            if sorted(claimed) != derived:
                errors.append(f"evidence_phases.{phase} does not equal command evidence")
            if advancing and not derived:
                errors.append(f"advancing receipt lacks {phase} evidence")
    return errors


def _read_receipt(path: Path, evidence_root: Path, *, schema_only: bool) -> tuple[bytes, dict[str, Any]]:
    if path.is_symlink() or not path.is_file():
        raise ProgramError(f"receipt path is not a regular non-symlink file: {path}")
    resolved = path.resolve(strict=True)
    if not schema_only:
        try:
            resolved.relative_to(evidence_root.resolve(strict=True))
        except (OSError, ValueError) as exc:
            raise ProgramError(f"receipt must be under {evidence_root}") from exc
    raw = resolved.read_bytes()
    try:
        receipt = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProgramError(f"invalid receipt JSON: {exc}") from exc
    if not isinstance(receipt, dict):
        raise ProgramError("receipt root must be an object")
    return raw, receipt


def _linked_worker_errors(receipt: dict[str, Any], evidence_root: Path) -> list[str]:
    if receipt.get("role") != "checker":
        return []
    rel = receipt.get("worker_receipt_path")
    if not isinstance(rel, str) or not _valid_relative_path(rel):
        return ["worker_receipt_path is unsafe"]
    worker_path = evidence_root / rel
    try:
        raw, worker = _read_receipt(worker_path, evidence_root, schema_only=False)
    except ProgramError as exc:
        return [f"linked worker receipt invalid: {exc}"]
    errors: list[str] = []
    digest = hashlib.sha256(raw).hexdigest()
    if not hmac.compare_digest(digest, str(receipt.get("worker_receipt_sha256", ""))):
        errors.append("linked worker receipt digest mismatch")
    errors.extend(f"linked worker: {error}" for error in _receipt_shape_errors(worker))
    if worker.get("role") != "worker" or worker.get("verdict") != "READY_FOR_CHECK":
        errors.append("linked receipt is not a READY_FOR_CHECK worker receipt")
    if worker.get("package_id") != receipt.get("package_id"):
        errors.append("linked worker package_id mismatch")
    if worker.get("actor_id") != receipt.get("doer_actor_id"):
        errors.append("doer_actor_id does not match linked worker")
    if worker.get("model_family") != receipt.get("doer_model_family"):
        errors.append("doer_model_family does not match linked worker")
    if worker.get("actor_id") == receipt.get("actor_id"):
        errors.append("checker actor equals linked worker actor")
    if worker.get("repositories") != receipt.get("repositories"):
        errors.append("checker repository evidence does not equal linked worker candidate")
    package = package_index().get(str(receipt.get("package_id")))
    if package and package.get("risk") in {"blocker", "high"} and worker.get("model_family") == receipt.get("model_family"):
        errors.append("critical checker model family equals worker model family")
    errors.extend(f"linked worker: {error}" for error in _attestation_errors(worker))
    if package:
        errors.extend(f"linked worker: {error}" for error in _repository_errors(worker, package))
        errors.extend(f"linked worker: {error}" for error in _command_evidence_errors(worker, package, worker_path.parent))
        errors.extend(f"linked worker: {error}" for error in _frozen_artifact_errors(worker))
    return errors


def validate_receipt(path: Path, *, schema_only: bool = False, evidence_root: Path | None = None) -> int:
    evidence_root = evidence_root or Path(os.environ.get("WORKROOM_EVIDENCE_ROOT", str(EVIDENCE_ROOT)))
    try:
        raw, receipt = _read_receipt(path, evidence_root, schema_only=schema_only)
        packages = package_index()
    except ProgramError as exc:
        print(f"FAIL receipt: {exc}")
        return 1

    errors = _receipt_shape_errors(receipt)
    package_id = receipt.get("package_id")
    package = packages.get(package_id)
    if package is None:
        errors.append(f"unknown package {package_id!r}")
    elif receipt.get("actor_role") != (package_owner(package) if receipt.get("role") == "worker" else package_checker(package)):
        errors.append("actor_role does not match package-assigned role")

    if not schema_only and package is not None:
        errors.extend(_attestation_errors(receipt))
        errors.extend(_frozen_artifact_errors(receipt))
        errors.extend(_repository_errors(receipt, package))
        errors.extend(_command_evidence_errors(receipt, package, path.parent))
        errors.extend(_linked_worker_errors(receipt, evidence_root))
        if receipt.get("verdict") in {"READY_FOR_CHECK", "PASS"} and not receipt.get("frozen_artifacts"):
            errors.append("advancing receipt must bind at least one frozen contract/oracle artifact")

    if errors:
        for error in dict.fromkeys(errors):
            print(f"ERROR {error}")
        print(f"FAIL receipt: {len(set(errors))} error(s)")
        return 1
    digest = hashlib.sha256(raw).hexdigest()
    mode = "schema" if schema_only else "operational"
    print(f"PASS receipt {mode}: {package_id} {receipt.get('role')} {receipt.get('verdict')}; sha256={digest}")
    return 0


def _passing_dependency_receipt(package_id: str) -> bool:
    if not EVIDENCE_ROOT.is_dir():
        return False
    for path in sorted(EVIDENCE_ROOT.glob(f"{package_id}/*/checker.json")):
        try:
            receipt = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(receipt, dict) or receipt.get("verdict") != "PASS":
            continue
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink):
            if validate_receipt(path, evidence_root=EVIDENCE_ROOT) == 0:
                return True
    return False


def _readiness_blocks(package_id: str) -> list[str]:
    packages = package_index()
    package = packages.get(package_id)
    if package is None:
        return [f"unknown package {package_id}"]

    blocks: list[str] = []
    try:
        native_report = _native_binding_report("R-00")
        blocks.extend(
            f"native binding integrity: {item}"
            for item in native_report["integrity_errors"]
        )
        blocks.extend(
            f"native binding authority: {item}"
            for item in native_report["authority_blocks"]
        )
    except Exception as exc:
        blocks.append(f"native binding verifier failed closed: {exc}")
    errors, _warnings = lint()
    if errors:
        blocks.append(f"workroom lint has {len(errors)} error(s)")

    matrix = load_json(MATRIX_PATH)
    rows = [
        row for row in matrix.get("checks", [])
        if isinstance(row, dict) and row.get("owner_package") == package_id
    ]
    if len(rows) != 1:
        blocks.append("acceptance row does not resolve exactly once")
    elif rows[0].get("runner_adapter") == "OPEN":
        blocks.append("frontier runner adapter is OPEN")
    if package_id == "F-LOCK" and matrix.get("status") != "frozen":
        blocks.append("acceptance matrix is not frozen")

    if package_id != "R-00":
        _pinned, source_pending = _pinned_source_shas()
        blocks.extend(source_pending)

    decisions = load_json(DECISIONS_PATH)
    decision_index = {
        row.get("id"): row for row in decisions.get("decisions", [])
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }
    for decision_id in package.get("required_decisions", []):
        decision = decision_index.get(decision_id)
        covered = decision.get("packages", []) if isinstance(decision, dict) else []
        if not isinstance(decision, dict) or decision.get("status") != "approved":
            blocks.append(f"required decision {decision_id} is not approved")
        elif package_id not in covered and "*" not in covered:
            blocks.append(f"required decision {decision_id} does not authorize {package_id}")

    try:
        auditions = load_json(AUDITIONS_PATH)
    except ProgramError as exc:
        blocks.append(str(exc))
        auditions = {}
    if auditions.get("suite_state") != "frozen":
        blocks.append("audition suite is not frozen")
    qualifications = auditions.get("qualifications", [])
    if not isinstance(qualifications, list):
        qualifications = []
    selected: dict[str, dict[str, Any]] = {}
    for role in (package_owner(package), package_checker(package)):
        candidates = [
            row for row in qualifications
            if isinstance(row, dict)
            and row.get("role") == role
            and row.get("status") == "PASS"
            and (package_id in row.get("packages", []) or "*" in row.get("packages", []))
        ]
        if len(candidates) != 1:
            blocks.append(f"exactly one current qualification is required for role {role}")
        else:
            selected[str(role)] = candidates[0]
    worker = selected.get(str(package_owner(package)))
    checker = selected.get(str(package_checker(package)))
    if worker and checker:
        if worker.get("actor_id") == checker.get("actor_id"):
            blocks.append("qualified worker and checker actors are identical")
        if package.get("risk") in {"blocker", "high"} and worker.get("model_family") == checker.get("model_family"):
            blocks.append("critical worker and checker model families are identical")

    for dependency in package.get("depends_on", []):
        if not _passing_dependency_receipt(dependency):
            blocks.append(f"dependency {dependency} lacks a validated PASS checker receipt")
    return list(dict.fromkeys(blocks))


def print_ready(package_id: str) -> int:
    try:
        blocks = _readiness_blocks(package_id)
    except ProgramError as exc:
        print(f"BLOCKED {exc}")
        return 2
    if blocks:
        for block in blocks:
            print(f"BLOCKED {block}")
        print(f"NOT READY {package_id}: {len(blocks)} blocker(s)")
        return 2
    print(f"READY {package_id}")
    return 0


def native_binding_status(package_id: str) -> int:
    try:
        report = _native_binding_report(package_id)
    except Exception as exc:
        print(f"ERROR native binding verifier failed closed: {exc}")
        return 1
    for error in report["integrity_errors"]:
        print(f"ERROR {error}")
    for block in report["authority_blocks"]:
        print(f"BLOCKED {block}")
    if report["integrity_errors"]:
        print("INVALID native binding")
        return 1
    if report["authority_blocks"]:
        print("VALID integrity; NOT AUTHORIZED")
        return 2
    print("READY native binding")
    return 0


def selfcheck() -> int:
    completed = subprocess.run(
        [
            sys.executable, "-m", "unittest", "discover",
            "-s", str(ROOT / "scripts"), "-p", "test_*.py", "-q",
        ],
        cwd=ROOT,
        check=False,
    )
    return completed.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("lint")
    sub.add_parser("frontier-status")
    frontier_review = sub.add_parser("frontier-review-status")
    frontier_review.add_argument("package_id")
    native_status = sub.add_parser("native-binding-status")
    native_status.add_argument("package_id")
    ready = sub.add_parser("ready")
    ready.add_argument("package_id")
    sub.add_parser("selfcheck")
    packet = sub.add_parser("packet")
    packet.add_argument("package_id")
    packet.add_argument("role", choices=["worker", "checker"])
    packet.add_argument("--preview", action="store_true")
    receipt = sub.add_parser("receipt")
    receipt.add_argument("path", type=Path)
    receipt.add_argument("--schema-only", action="store_true")
    args = parser.parse_args()

    if args.command == "lint":
        return print_lint()
    if args.command == "frontier-status":
        return frontier_status()
    if args.command == "frontier-review-status":
        return frontier_review_status(args.package_id)
    if args.command == "native-binding-status":
        return native_binding_status(args.package_id)
    if args.command == "ready":
        return print_ready(args.package_id)
    if args.command == "selfcheck":
        return selfcheck()
    if args.command == "packet":
        return render_packet(args.package_id, args.role, preview=args.preview)
    if args.command == "receipt":
        path = args.path if args.path.is_absolute() else ROOT / args.path
        return validate_receipt(path, schema_only=args.schema_only)
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
