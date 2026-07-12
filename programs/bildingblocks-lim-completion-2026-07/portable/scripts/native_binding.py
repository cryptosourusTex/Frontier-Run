#!/usr/bin/env python3
"""Content-bind a portable program to a native Frontier-Run sprint.

The committed selector names a native output by digest.  The selected native
output, in turn, binds the portable program's tracked content.  Location comes
only from two environment variables; neither committed document may contain a
host filesystem path.

This module deliberately separates integrity from authority.  A cryptographically
and structurally valid binding is not a release authorization.  Release also
requires closed/DONE/complete native state, no portfolio blockers, and an
independent PASS attestation supplied by the caller.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterator, Mapping, Sequence
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
PROGRAM_ID = "bildingblocks-lim-completion-2026-07"
SELECTOR_REL = PurePosixPath("control/NATIVE_RUNTIME_LOCK.json")
SELECTOR_SCHEMA = "bildingblocks-lim/native-runtime-lock-v1"
BINDING_SCHEMA = "bildingblocks-lim/native-room-binding-v1"
MANIFEST_SCHEMA = "sha256-file-manifest-v1"
RUN_ROOT_ENV = "WORKROOM_NATIVE_RUN_ROOT"
CHECKOUT_ENV = "WORKROOM_FRONTIER_RUN_CHECKOUT"
SOURCES_REL = PurePosixPath("04_INPUTS/sources.lock.json")

SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
GIT_OID = re.compile(r"^[0-9a-f]{40,64}$")
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")

SELECTOR_FIELDS = {"schema_version", "program_id", "bindings"}
SELECTOR_ROW_FIELDS = {
    "package_id", "run_id", "room_id", "sprint_id", "binding_output", "sha256"
}
BINDING_FIELDS = {
    "schema_version", "program_id", "package_id", "portable", "governance", "sources", "native"
}
PORTABLE_FIELDS = {
    "repository", "publication_path", "content_commit", "git_tree",
    "manifest_algorithm", "manifest_sha256", "excluded_paths",
}
GOVERNANCE_FIELDS = {"repository", "ref"}
SOURCE_FIELDS = {"repository", "ref"}
NATIVE_FIELDS = {"run_id", "room_id", "sprint_id"}
NATIVE_FIELD_NAMES = ("run_id", "room_id", "sprint_id")
EXPECTED_SOURCE_IDS = {"frontier_run", "lim", "bildingblocks"}
MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_JSON_DEPTH = 128
MAX_NATIVE_FILES = 50_000
MAX_NATIVE_FILE_BYTES = 1024 * 1024 * 1024
MAX_NATIVE_TOTAL_BYTES = 4 * 1024 * 1024 * 1024
MAX_GOVERNANCE_FILES = 10_000
MAX_GOVERNANCE_FILE_BYTES = 64 * 1024 * 1024
MAX_GOVERNANCE_TOTAL_BYTES = 512 * 1024 * 1024
GIT_TIMEOUT = 20
TRUSTED_GIT_CANDIDATES = (
    Path("/usr/bin/git"), Path("/bin/git"),
    Path("/opt/homebrew/bin/git"), Path("/usr/local/bin/git"),
)

GitRunner = Callable[..., subprocess.CompletedProcess[Any]]
ValidatorRunner = Callable[..., subprocess.CompletedProcess[Any]]


class BindingError(ValueError):
    """Raised when a binding cannot be generated or verified safely."""


@dataclass(frozen=True)
class AuthorityAttestation:
    """Externally validated authority; never loaded from the binding itself."""

    package_id: str
    run_id: str
    room_id: str
    sprint_id: str
    binding_sha256: str
    verdict: str


@dataclass(frozen=True)
class BindingReport:
    integrity_errors: tuple[str, ...]
    authority_blocks: tuple[str, ...]
    binding_sha256: str | None = None

    @property
    def integrity_valid(self) -> bool:
        return not self.integrity_errors

    @property
    def release_ready(self) -> bool:
        return not self.integrity_errors and not self.authority_blocks

    def readiness_blocks(self) -> list[str]:
        return [
            *(f"native binding integrity: {item}" for item in self.integrity_errors),
            *(f"native binding authority: {item}" for item in self.authority_blocks),
        ]


@dataclass
class _PortableFacts:
    repo_root: Path
    publication_path: str
    repository: str
    head: str
    git_tree: str
    manifest_sha256: str
    manifest_files: tuple[Path, ...]


@dataclass
class _NativeContext:
    run_root: Path
    portfolio_dir: Path
    portfolio: dict[str, Any]
    project: dict[str, Any]
    room: Path
    room_doc: dict[str, Any]
    state: dict[str, Any]
    sprint_dir: Path
    sprint: dict[str, Any]
    result_path: Path
    result: dict[str, Any]
    binding_path: Path


@dataclass(frozen=True)
class _FileFingerprint:
    device: int
    inode: int
    mode: int
    size: int
    mtime_ns: int
    ctime_ns: int
    nlink: int
    sha256: str


@dataclass
class _PrivateNativeSnapshot:
    temporary: tempfile.TemporaryDirectory[str]
    source_root: Path
    root: Path
    source_files: dict[str, _FileFingerprint]

    def cleanup(self) -> None:
        self.temporary.cleanup()


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=True) + "\n").encode("utf-8")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _exact_fields(value: Any, expected: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise BindingError(f"{label} must be an object")
    if set(value) != expected:
        missing = sorted(expected - set(value))
        extra = sorted(set(value) - expected)
        raise BindingError(f"{label} fields differ; missing={missing}, extra={extra}")
    return value


def _safe_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not SAFE_ID.fullmatch(value):
        raise BindingError(f"{label} must contain only letters, digits, dot, underscore, and hyphen")
    return value


def _sha40(value: Any, label: str) -> str:
    if not isinstance(value, str) or not SHA40.fullmatch(value):
        raise BindingError(f"{label} must be a lowercase 40-hex commit")
    return value


def _sha256(value: Any, label: str, *, allow_open: bool = False) -> str:
    if allow_open and value == "OPEN":
        return value
    if not isinstance(value, str) or not SHA256.fullmatch(value):
        raise BindingError(f"{label} must be 64 lowercase hex characters")
    return value


def _relative_path(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise BindingError(f"{label} must be a normalized relative POSIX path")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise BindingError(f"{label} must be a normalized relative POSIX path")
    return value


def _binding_output(value: Any) -> str:
    value = _relative_path(value, "binding_output")
    parts = PurePosixPath(value).parts
    if len(parts) != 2 or parts[0] != "OUTPUTS" or parts[1] in {"", ".", ".."}:
        raise BindingError("binding_output must be one filename directly under OUTPUTS")
    return value


def _contains_host_path(value: Any) -> bool:
    if isinstance(value, dict):
        return any(_contains_host_path(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_host_path(item) for item in value)
    if not isinstance(value, str):
        return False
    return value.startswith(("/", "~/")) or bool(WINDOWS_ABSOLUTE.match(value))


def _assert_no_host_paths(value: Any, label: str) -> None:
    if _contains_host_path(value):
        raise BindingError(f"{label} must not contain host filesystem paths")


def _assert_no_symlink_components(path: Path, label: str, *, require_leaf: bool = True) -> Path:
    if not path.is_absolute():
        raise BindingError(f"{label} must be absolute")
    current = Path(path.anchor)
    parts = path.parts[1:]
    for index, part in enumerate(parts):
        current /= part
        if not require_leaf and index == len(parts) - 1 and not current.exists():
            break
        try:
            info = current.lstat()
        except OSError as exc:
            raise BindingError(f"cannot inspect {label}: {exc}") from exc
        if stat.S_ISLNK(info.st_mode):
            raise BindingError(f"{label} contains a symbolic-link component: {current}")
    return path


def _checked_dir(path: Path, label: str) -> Path:
    _assert_no_symlink_components(path, label)
    try:
        info = path.lstat()
    except OSError as exc:
        raise BindingError(f"cannot inspect {label}: {exc}") from exc
    if not stat.S_ISDIR(info.st_mode):
        raise BindingError(f"{label} is not a directory")
    return path


def _checked_file(path: Path, label: str) -> Path:
    _assert_no_symlink_components(path, label)
    try:
        info = path.lstat()
    except OSError as exc:
        raise BindingError(f"cannot inspect {label}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise BindingError(f"{label} is not a regular file")
    if info.st_nlink != 1:
        raise BindingError(f"{label} must have exactly one hard link")
    return path


def _read_regular_bytes(path: Path, label: str, *, maximum: int) -> bytes:
    _checked_file(path, label)
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow:
        raise BindingError("this platform cannot enforce no-follow file reads")
    try:
        descriptor = os.open(path, os.O_RDONLY | nofollow)
    except OSError as exc:
        raise BindingError(f"cannot open {label} without following links: {exc}") from exc
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise BindingError(f"{label} changed before its protected read")
        if before.st_size > maximum:
            raise BindingError(f"{label} exceeds the {maximum}-byte size limit")
        chunks: list[bytes] = []
        remaining = maximum + 1
        while remaining:
            chunk = os.read(descriptor, min(1024 * 1024, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
        if len(raw) > maximum:
            raise BindingError(f"{label} exceeds the {maximum}-byte size limit")
        after = os.fstat(descriptor)
        stable = (
            before.st_dev, before.st_ino, before.st_mode, before.st_size,
            before.st_mtime_ns, before.st_ctime_ns, before.st_nlink,
        ) == (
            after.st_dev, after.st_ino, after.st_mode, after.st_size,
            after.st_mtime_ns, after.st_ctime_ns, after.st_nlink,
        )
        if not stable or len(raw) != after.st_size:
            raise BindingError(f"{label} changed during its protected read")
        return raw
    finally:
        os.close(descriptor)


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise BindingError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise BindingError(f"non-finite JSON number is forbidden: {value}")


def _check_json_depth(value: Any, label: str) -> None:
    pending: list[tuple[Any, int]] = [(value, 1)]
    while pending:
        item, depth = pending.pop()
        if depth > MAX_JSON_DEPTH:
            raise BindingError(f"{label} exceeds the maximum JSON nesting depth")
        if isinstance(item, dict):
            pending.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)


def _loads_json(raw: bytes, label: str) -> dict[str, Any]:
    if len(raw) > MAX_JSON_BYTES:
        raise BindingError(f"{label} exceeds the JSON size limit")
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_pairs,
            parse_constant=_reject_json_constant,
        )
    except BindingError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise BindingError(f"cannot read {label}: {exc}") from exc
    if not isinstance(value, dict):
        raise BindingError(f"{label} must contain a JSON object")
    _check_json_depth(value, label)
    return value


def _load_json(path: Path, label: str) -> dict[str, Any]:
    return _loads_json(_read_regular_bytes(path, label, maximum=MAX_JSON_BYTES), label)


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    _checked_dir(path.parent, f"parent of {path.name}")
    if path.exists() and path.is_symlink():
        raise BindingError(f"refusing to replace symbolic link: {path}")
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    if temporary.exists():
        raise BindingError(f"temporary output already exists: {temporary}")
    try:
        temporary.write_bytes(_json_bytes(value))
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _completed_bytes(completed: subprocess.CompletedProcess[Any]) -> tuple[bytes, bytes]:
    stdout = completed.stdout or b""
    stderr = completed.stderr or b""
    if isinstance(stdout, str):
        stdout = stdout.encode("utf-8")
    if isinstance(stderr, str):
        stderr = stderr.encode("utf-8")
    return stdout, stderr


def _trusted_git() -> Path:
    for candidate in TRUSTED_GIT_CANDIDATES:
        try:
            info = candidate.lstat()
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode):
            if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
                continue
            return candidate
    raise BindingError("no trusted absolute Git executable is available")


def _git_environment() -> dict[str, str]:
    return {
        "PATH": "/usr/bin:/bin",
        "HOME": "/nonexistent",
        "XDG_CONFIG_HOME": "/nonexistent",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "LANG": "C",
        "LC_ALL": "C",
    }


def _git_result(
    repo: Path,
    args: Sequence[str],
    *,
    runner: GitRunner = subprocess.run,
    allow_codes: set[int] | None = None,
) -> tuple[int, bytes]:
    executable = _trusted_git()
    argv = [
        str(executable),
        "-c", "core.fsmonitor=false",
        "-c", "core.hooksPath=/dev/null",
        "-c", "core.attributesFile=/dev/null",
        "-c", "diff.external=",
        "-c", "credential.helper=",
        "-C", str(repo),
        *args,
    ]
    try:
        completed = runner(
            argv,
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_git_environment(),
            timeout=GIT_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BindingError(f"trusted Git {' '.join(args)} failed to execute: {exc}") from exc
    allowed = allow_codes or {0}
    stdout, stderr = _completed_bytes(completed)
    if completed.returncode not in allowed:
        detail = stderr.decode("utf-8", "replace").strip()
        raise BindingError(f"git {' '.join(args)} failed: {detail or completed.returncode}")
    return completed.returncode, stdout


def _git(
    repo: Path,
    args: Sequence[str],
    *,
    runner: GitRunner = subprocess.run,
    allow_codes: set[int] | None = None,
) -> bytes:
    return _git_result(repo, args, runner=runner, allow_codes=allow_codes)[1]


def _repo_key(value: str) -> str:
    raw = value.strip()
    if raw.startswith("git@github.com:"):
        path = raw.split(":", 1)[1]
        return f"github.com/{path.removesuffix('.git').lower()}"
    parsed = urlsplit(raw)
    if parsed.scheme in {"https", "http", "ssh"} and parsed.hostname:
        path = parsed.path.strip("/").removesuffix(".git")
        return f"{parsed.hostname.lower()}/{path.lower()}"
    return raw.rstrip("/").removesuffix(".git").lower()


def _selector_document(path: Path, *, allow_open: bool) -> dict[str, Any]:
    value = _exact_fields(_load_json(path, "native runtime selector"), SELECTOR_FIELDS, "selector")
    if value.get("schema_version") != SELECTOR_SCHEMA:
        raise BindingError("unsupported native runtime selector schema")
    if value.get("program_id") != PROGRAM_ID:
        raise BindingError("selector program_id mismatch")
    rows = value.get("bindings")
    if not isinstance(rows, list) or not rows:
        raise BindingError("selector bindings must be a non-empty array")
    seen: set[str] = set()
    for index, raw in enumerate(rows):
        row = _exact_fields(raw, SELECTOR_ROW_FIELDS, f"selector.bindings[{index}]")
        package_id = _safe_id(row.get("package_id"), f"selector.bindings[{index}].package_id")
        if package_id in seen:
            raise BindingError(f"duplicate selector package_id: {package_id}")
        seen.add(package_id)
        for field in ("run_id", "room_id", "sprint_id"):
            _safe_id(row.get(field), f"selector.bindings[{index}].{field}")
        _binding_output(row.get("binding_output"))
        _sha256(row.get("sha256"), f"selector.bindings[{index}].sha256", allow_open=allow_open)
    _assert_no_host_paths(value, "selector")
    return value


def _selector_row(selector: dict[str, Any], package_id: str) -> dict[str, Any]:
    rows = [row for row in selector["bindings"] if row.get("package_id") == package_id]
    if len(rows) != 1:
        raise BindingError(f"selector must resolve package {package_id!r} exactly once")
    return rows[0]


def _binding_document(value: dict[str, Any]) -> dict[str, Any]:
    _exact_fields(value, BINDING_FIELDS, "binding")
    if value.get("schema_version") != BINDING_SCHEMA:
        raise BindingError("unsupported native room binding schema")
    if value.get("program_id") != PROGRAM_ID:
        raise BindingError("binding program_id mismatch")
    _safe_id(value.get("package_id"), "binding.package_id")

    portable = _exact_fields(value.get("portable"), PORTABLE_FIELDS, "binding.portable")
    if not isinstance(portable.get("repository"), str) or not portable["repository"]:
        raise BindingError("binding.portable.repository is required")
    _relative_path(portable.get("publication_path"), "binding.portable.publication_path")
    _sha40(portable.get("content_commit"), "binding.portable.content_commit")
    tree = portable.get("git_tree")
    if not isinstance(tree, str) or not GIT_OID.fullmatch(tree):
        raise BindingError("binding.portable.git_tree must be a Git object id")
    if portable.get("manifest_algorithm") != MANIFEST_SCHEMA:
        raise BindingError("unsupported portable manifest algorithm")
    _sha256(portable.get("manifest_sha256"), "binding.portable.manifest_sha256")
    if portable.get("excluded_paths") != [str(SELECTOR_REL)]:
        raise BindingError("portable manifest must exclude only the native runtime selector")

    governance = _exact_fields(value.get("governance"), GOVERNANCE_FIELDS, "binding.governance")
    if not isinstance(governance.get("repository"), str) or not governance["repository"]:
        raise BindingError("binding.governance.repository is required")
    _sha40(governance.get("ref"), "binding.governance.ref")

    sources = value.get("sources")
    if not isinstance(sources, dict) or set(sources) != EXPECTED_SOURCE_IDS:
        raise BindingError("binding.sources must contain exactly frontier_run, lim, and bildingblocks")
    for source_id, raw in sources.items():
        source = _exact_fields(raw, SOURCE_FIELDS, f"binding.sources.{source_id}")
        if not isinstance(source.get("repository"), str) or not source["repository"]:
            raise BindingError(f"binding.sources.{source_id}.repository is required")
        _sha40(source.get("ref"), f"binding.sources.{source_id}.ref")

    native = _exact_fields(value.get("native"), NATIVE_FIELDS, "binding.native")
    for field in NATIVE_FIELDS:
        _safe_id(native.get(field), f"binding.native.{field}")
    _assert_no_host_paths(value, "binding")
    return value


def _source_contract(portable_root: Path) -> tuple[str, dict[str, dict[str, str]], str]:
    document = _load_json(portable_root / Path(SOURCES_REL), "sources lock")
    sources = document.get("sources")
    if not isinstance(sources, dict) or not EXPECTED_SOURCE_IDS <= set(sources):
        raise BindingError("sources lock lacks the required repositories")
    expected: dict[str, dict[str, str]] = {}
    for source_id in sorted(EXPECTED_SOURCE_IDS):
        item = sources.get(source_id)
        if not isinstance(item, dict) or not isinstance(item.get("repository"), str):
            raise BindingError(f"sources lock {source_id} repository is missing")
        if source_id == "frontier_run":
            ref = item.get("reviewed_sha")
        else:
            reviewed = item.get("reviewed_sha")
            ref = reviewed if isinstance(reviewed, str) and SHA40.fullmatch(reviewed) else (
                item.get("revalidation_candidate_sha") or item.get("observed_head_sha")
            )
        expected[source_id] = {
            "repository": item["repository"],
            "ref": _sha40(ref, f"sources lock {source_id} ref"),
        }
    governance_ref = expected["frontier_run"]["ref"]
    publication_path = sources["frontier_run"].get("publication_path")
    publication_path = _relative_path(publication_path, "sources lock frontier_run publication_path")
    return governance_ref, expected, publication_path


def _git_status(repo_root: Path, publication_path: str, *, runner: GitRunner) -> list[str]:
    raw = _git(
        repo_root,
        ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--", publication_path],
        runner=runner,
    )
    if not raw:
        return []
    paths: list[str] = []
    tokens = [token for token in raw.split(b"\0") if token]
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if len(token) < 4:
            raise BindingError("cannot parse git status output")
        status_code = token[:2].decode("ascii", "replace")
        paths.append(token[3:].decode("utf-8", "strict"))
        if "R" in status_code or "C" in status_code:
            index += 1
            if index >= len(tokens):
                raise BindingError("cannot parse renamed git status entry")
            paths.append(tokens[index].decode("utf-8", "strict"))
        index += 1
    return paths


def _manifest(
    portable_root: Path,
    repo_root: Path,
    publication_path: str,
    *,
    runner: GitRunner,
) -> tuple[str, tuple[Path, ...]]:
    raw = _git(
        repo_root,
        ["ls-files", "--stage", "-z", "--", publication_path],
        runner=runner,
    )
    rows: list[dict[str, str]] = []
    files: list[Path] = []
    selector_seen = False
    publication = PurePosixPath(publication_path)
    for token in (item for item in raw.split(b"\0") if item):
        try:
            header, raw_path = token.split(b"\t", 1)
            mode, _oid, stage = header.decode("ascii").split(" ")
            repo_relative = PurePosixPath(raw_path.decode("utf-8"))
            root_relative = repo_relative.relative_to(publication)
        except (ValueError, UnicodeDecodeError) as exc:
            raise BindingError("cannot parse git ls-files manifest") from exc
        if stage != "0" or mode not in {"100644", "100755"}:
            raise BindingError(f"portable tracked entry is not a regular stage-0 file: {repo_relative}")
        if root_relative == SELECTOR_REL:
            selector_seen = True
            continue
        path = portable_root.joinpath(*root_relative.parts)
        _checked_file(path, f"portable file {root_relative}")
        rows.append({"path": str(root_relative), "mode": mode, "sha256": _sha256_file(path)})
        files.append(path)
    if not selector_seen:
        raise BindingError("native runtime selector must be tracked before binding generation")
    rows.sort(key=lambda row: row["path"].encode("utf-8"))
    payload = {"schema_version": MANIFEST_SCHEMA, "files": rows}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return _sha256_bytes(canonical), tuple(files)


def _portable_facts(
    portable_root: Path,
    *,
    runner: GitRunner,
    allow_selector_dirty: bool,
) -> _PortableFacts:
    portable_root = portable_root.absolute()
    _checked_dir(portable_root, "portable root")
    repo_root = Path(_git(portable_root, ["rev-parse", "--show-toplevel"], runner=runner).decode().strip())
    _checked_dir(repo_root, "portable Git root")
    try:
        publication = portable_root.relative_to(repo_root)
    except ValueError as exc:
        raise BindingError("portable root is outside its Git worktree") from exc
    publication_path = publication.as_posix()
    if not publication_path or publication_path == ".":
        raise BindingError("portable publication must be a nested Git path")
    expected_selector = f"{publication_path}/{SELECTOR_REL}"
    dirty = _git_status(repo_root, publication_path, runner=runner)
    if dirty and (not allow_selector_dirty or any(path != expected_selector for path in dirty)):
        raise BindingError(f"portable publication is dirty outside the selector: {dirty}")
    repository = _git(repo_root, ["remote", "get-url", "origin"], runner=runner).decode().strip()
    head = _sha40(_git(repo_root, ["rev-parse", "HEAD"], runner=runner).decode().strip(), "portable HEAD")
    tree = _git(repo_root, ["rev-parse", f"HEAD:{publication_path}"], runner=runner).decode().strip()
    if not GIT_OID.fullmatch(tree):
        raise BindingError("portable publication tree is not a Git object id")
    digest, files = _manifest(portable_root, repo_root, publication_path, runner=runner)
    return _PortableFacts(repo_root, publication_path, repository, head, tree, digest, files)


def _verify_portable(
    binding: dict[str, Any],
    expected_sources: dict[str, dict[str, str]],
    portable_root: Path,
    *,
    runner: GitRunner,
) -> _PortableFacts:
    facts = _portable_facts(portable_root, runner=runner, allow_selector_dirty=False)
    portable = binding["portable"]
    expected_repo = expected_sources["frontier_run"]["repository"]
    if portable["repository"] != expected_repo:
        raise BindingError("binding portable repository differs from sources lock")
    if _repo_key(facts.repository) != _repo_key(expected_repo):
        raise BindingError("portable Git origin differs from sources lock")
    if portable["publication_path"] != facts.publication_path:
        raise BindingError("binding publication path differs from the executing packet")
    if portable["manifest_sha256"] != facts.manifest_sha256:
        raise BindingError("portable content manifest digest mismatch")

    content_commit = portable["content_commit"]
    ancestor_code, _ancestor_output = _git_result(
        facts.repo_root,
        ["merge-base", "--is-ancestor", content_commit, facts.head],
        runner=runner,
        allow_codes={0, 1},
    )
    if ancestor_code != 0:
        raise BindingError("binding content commit is not an ancestor of current HEAD")
    committed_tree = _git(
        facts.repo_root,
        ["rev-parse", f"{content_commit}:{facts.publication_path}"],
        runner=runner,
    ).decode().strip()
    if committed_tree != portable["git_tree"]:
        raise BindingError("binding Git tree does not match its content commit")
    changed_raw = _git(
        facts.repo_root,
        ["diff", "--no-ext-diff", "--no-textconv", "--name-only", "-z", content_commit, facts.head, "--", facts.publication_path],
        runner=runner,
    )
    changed = [item.decode("utf-8") for item in changed_raw.split(b"\0") if item]
    expected_selector = f"{facts.publication_path}/{SELECTOR_REL}"
    if any(path != expected_selector for path in changed):
        raise BindingError(f"current HEAD differs from bound content outside the selector: {changed}")
    return facts


def _resolve_environment(environ: Mapping[str, str]) -> tuple[Path, Path]:
    values: list[Path] = []
    for name, label in ((RUN_ROOT_ENV, "native run root"), (CHECKOUT_ENV, "Frontier checkout")):
        raw = environ.get(name)
        if not raw:
            raise BindingError(f"{name} is required")
        path = Path(raw)
        if not path.is_absolute():
            raise BindingError(f"{name} must be an absolute path")
        values.append(_checked_dir(path, label))
    return values[0], values[1]


def _tree_files(root: Path, label: str) -> tuple[Path, ...]:
    _checked_dir(root, label)
    files: list[Path] = []
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            entries = sorted(os.scandir(directory), key=lambda item: item.name)
        except OSError as exc:
            raise BindingError(f"cannot scan {label}: {exc}") from exc
        for entry in entries:
            path = Path(entry.path)
            info = entry.stat(follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode):
                raise BindingError(f"{label} contains a symbolic link: {path}")
            if stat.S_ISDIR(info.st_mode):
                pending.append(path)
            elif stat.S_ISREG(info.st_mode):
                if info.st_nlink != 1:
                    raise BindingError(f"{label} contains a hard-linked file: {path}")
                files.append(path)
            else:
                raise BindingError(f"{label} contains a non-regular filesystem entry: {path}")
    return tuple(sorted(files))


def _trusted_temp_parent() -> Path:
    for candidate in (Path("/private/tmp"), Path("/tmp")):
        try:
            _assert_no_symlink_components(candidate, "private temporary parent")
            info = candidate.lstat()
        except (BindingError, OSError):
            continue
        if stat.S_ISDIR(info.st_mode):
            return candidate
    raise BindingError("no non-symlink private temporary parent is available")


def _fingerprint(info: os.stat_result, digest: str) -> _FileFingerprint:
    return _FileFingerprint(
        info.st_dev, info.st_ino, info.st_mode, info.st_size,
        info.st_mtime_ns, info.st_ctime_ns, info.st_nlink, digest,
    )


def _same_file_state(left: os.stat_result, right: os.stat_result) -> bool:
    return (
        left.st_dev, left.st_ino, left.st_mode, left.st_size,
        left.st_mtime_ns, left.st_ctime_ns, left.st_nlink,
    ) == (
        right.st_dev, right.st_ino, right.st_mode, right.st_size,
        right.st_mtime_ns, right.st_ctime_ns, right.st_nlink,
    )


def _write_all(descriptor: int, value: bytes) -> None:
    view = memoryview(value)
    while view:
        written = os.write(descriptor, view)
        if written <= 0:
            raise BindingError("private snapshot write made no progress")
        view = view[written:]


def _copy_tree_fds(
    source_fd: int,
    destination_fd: int,
    prefix: PurePosixPath,
    records: dict[str, _FileFingerprint],
    counters: list[int],
) -> None:
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory_flag = getattr(os, "O_DIRECTORY", 0)
    if not nofollow or not directory_flag:
        raise BindingError("this platform cannot enforce no-follow directory snapshots")
    try:
        names = sorted(os.listdir(source_fd), key=lambda value: value.encode("utf-8"))
    except OSError as exc:
        raise BindingError(f"cannot list native source snapshot: {exc}") from exc
    for name in names:
        if not name or name in {".", ".."} or "/" in name or "\x00" in name:
            raise BindingError("native source contains an unsafe filename")
        relative = PurePosixPath(name) if str(prefix) == "." else prefix / name
        try:
            initial = os.stat(name, dir_fd=source_fd, follow_symlinks=False)
        except OSError as exc:
            raise BindingError(f"cannot inspect native source {relative}: {exc}") from exc
        if stat.S_ISLNK(initial.st_mode):
            raise BindingError(f"native source contains a symbolic link: {relative}")
        if stat.S_ISDIR(initial.st_mode):
            try:
                os.mkdir(name, 0o700, dir_fd=destination_fd)
                child_source = os.open(name, os.O_RDONLY | directory_flag | nofollow, dir_fd=source_fd)
                child_destination = os.open(
                    name, os.O_RDONLY | directory_flag | nofollow, dir_fd=destination_fd,
                )
            except OSError as exc:
                raise BindingError(f"cannot create private native directory {relative}: {exc}") from exc
            try:
                _copy_tree_fds(child_source, child_destination, relative, records, counters)
            finally:
                os.close(child_source)
                os.close(child_destination)
            continue
        if not stat.S_ISREG(initial.st_mode):
            raise BindingError(f"native source contains a non-regular entry: {relative}")
        if initial.st_nlink != 1:
            raise BindingError(f"native source contains a hard-linked file: {relative}")
        counters[0] += 1
        counters[1] += initial.st_size
        if counters[0] > MAX_NATIVE_FILES:
            raise BindingError("native source exceeds the file-count limit")
        if initial.st_size > MAX_NATIVE_FILE_BYTES or counters[1] > MAX_NATIVE_TOTAL_BYTES:
            raise BindingError("native source exceeds the snapshot size limit")
        try:
            source_file = os.open(name, os.O_RDONLY | nofollow, dir_fd=source_fd)
        except OSError as exc:
            raise BindingError(f"cannot open native source {relative}: {exc}") from exc
        destination_file = -1
        try:
            opened = os.fstat(source_file)
            if not _same_file_state(initial, opened) or not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
                raise BindingError(f"native source changed before copying: {relative}")
            mode = 0o700 if opened.st_mode & stat.S_IXUSR else 0o600
            destination_file = os.open(
                name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow,
                mode,
                dir_fd=destination_fd,
            )
            digest = hashlib.sha256()
            copied = 0
            while True:
                chunk = os.read(source_file, 1024 * 1024)
                if not chunk:
                    break
                copied += len(chunk)
                if copied > MAX_NATIVE_FILE_BYTES:
                    raise BindingError(f"native source grew beyond its size limit: {relative}")
                digest.update(chunk)
                _write_all(destination_file, chunk)
            final = os.fstat(source_file)
            path_final = os.stat(name, dir_fd=source_fd, follow_symlinks=False)
            if not _same_file_state(opened, final) or not _same_file_state(final, path_final):
                raise BindingError(f"native source changed while copying: {relative}")
            if copied != final.st_size:
                raise BindingError(f"native source size changed while copying: {relative}")
            records[str(relative)] = _fingerprint(final, digest.hexdigest())
        finally:
            os.close(source_file)
            if destination_file >= 0:
                os.close(destination_file)


def _scan_tree_fd(
    source_fd: int,
    prefix: PurePosixPath,
    records: dict[str, _FileFingerprint],
    counters: list[int],
) -> None:
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory_flag = getattr(os, "O_DIRECTORY", 0)
    if not nofollow or not directory_flag:
        raise BindingError("this platform cannot enforce no-follow source verification")
    names = sorted(os.listdir(source_fd), key=lambda value: value.encode("utf-8"))
    for name in names:
        if not name or name in {".", ".."} or "/" in name or "\x00" in name:
            raise BindingError("native source contains an unsafe filename")
        relative = PurePosixPath(name) if str(prefix) == "." else prefix / name
        info = os.stat(name, dir_fd=source_fd, follow_symlinks=False)
        if stat.S_ISLNK(info.st_mode):
            raise BindingError(f"native source contains a symbolic link: {relative}")
        if stat.S_ISDIR(info.st_mode):
            child = os.open(name, os.O_RDONLY | directory_flag | nofollow, dir_fd=source_fd)
            try:
                _scan_tree_fd(child, relative, records, counters)
            finally:
                os.close(child)
            continue
        if not stat.S_ISREG(info.st_mode):
            raise BindingError(f"native source contains a non-regular entry: {relative}")
        if info.st_nlink != 1:
            raise BindingError(f"native source contains a hard-linked file: {relative}")
        counters[0] += 1
        counters[1] += info.st_size
        if counters[0] > MAX_NATIVE_FILES or info.st_size > MAX_NATIVE_FILE_BYTES or counters[1] > MAX_NATIVE_TOTAL_BYTES:
            raise BindingError("native source exceeds snapshot limits")
        descriptor = os.open(name, os.O_RDONLY | nofollow, dir_fd=source_fd)
        try:
            opened = os.fstat(descriptor)
            if not _same_file_state(info, opened):
                raise BindingError(f"native source changed before verification: {relative}")
            digest = hashlib.sha256()
            read = 0
            while True:
                chunk = os.read(descriptor, 1024 * 1024)
                if not chunk:
                    break
                read += len(chunk)
                digest.update(chunk)
            final = os.fstat(descriptor)
            path_final = os.stat(name, dir_fd=source_fd, follow_symlinks=False)
            if not _same_file_state(opened, final) or not _same_file_state(final, path_final) or read != final.st_size:
                raise BindingError(f"native source changed during verification: {relative}")
            records[str(relative)] = _fingerprint(final, digest.hexdigest())
        finally:
            os.close(descriptor)


def _scan_native_source(source_root: Path) -> dict[str, _FileFingerprint]:
    _checked_dir(source_root, "native source root")
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory_flag = getattr(os, "O_DIRECTORY", 0)
    descriptor = os.open(source_root, os.O_RDONLY | directory_flag | nofollow)
    try:
        records: dict[str, _FileFingerprint] = {}
        _scan_tree_fd(descriptor, PurePosixPath("."), records, [0, 0])
        return records
    finally:
        os.close(descriptor)


def _copy_native_tree(source_root: Path) -> _PrivateNativeSnapshot:
    """Copy native state before parsing it and bind the copy to source inodes/digests."""

    _checked_dir(source_root, "native source root")
    temporary = tempfile.TemporaryDirectory(prefix="frontier-native-", dir=str(_trusted_temp_parent()))
    base = Path(temporary.name)
    os.chmod(base, 0o700)
    destination = base / "run"
    destination.mkdir(mode=0o700)
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory_flag = getattr(os, "O_DIRECTORY", 0)
    source_fd = os.open(source_root, os.O_RDONLY | directory_flag | nofollow)
    destination_fd = os.open(destination, os.O_RDONLY | directory_flag | nofollow)
    try:
        records: dict[str, _FileFingerprint] = {}
        _copy_tree_fds(source_fd, destination_fd, PurePosixPath("."), records, [0, 0])
    except Exception:
        temporary.cleanup()
        raise
    finally:
        os.close(source_fd)
        os.close(destination_fd)
    if _scan_native_source(source_root) != records:
        temporary.cleanup()
        raise BindingError("native source changed while its private snapshot was created")
    return _PrivateNativeSnapshot(temporary, source_root, destination, records)


def _verify_native_source_unchanged(snapshot: _PrivateNativeSnapshot) -> None:
    if _scan_native_source(snapshot.source_root) != snapshot.source_files:
        raise BindingError("native source changed after its private snapshot was created")


def _native_context(
    row: dict[str, Any],
    run_root: Path,
    *,
    require_binding: bool,
    source_run_root: Path | None = None,
    rebase_portfolio: bool = False,
) -> _NativeContext:
    portfolio_dir = _checked_dir(run_root / "portfolio", "native portfolio directory")
    portfolio = _load_json(portfolio_dir / "portfolio-run.json", "portfolio-run.json")
    _checked_file(portfolio_dir / "log.jsonl", "portfolio log")
    if portfolio.get("schema_version") != "frontier-run/portfolio-run-v1":
        raise BindingError("unsupported native portfolio schema")
    if portfolio.get("run_id") != row["run_id"]:
        raise BindingError("selector run_id differs from native portfolio")
    projects = portfolio.get("projects")
    if not isinstance(projects, list):
        raise BindingError("native portfolio projects must be an array")

    project_roots: list[Path] = []
    matches: list[tuple[int, Path]] = []
    projects_root = _checked_dir(run_root / "projects", "native projects root")
    source_projects_root = (source_run_root or run_root) / "projects"
    for index, project in enumerate(projects):
        if not isinstance(project, dict):
            raise BindingError(f"portfolio project[{index}] must be an object")
        raw_path = project.get("room_path")
        if not isinstance(raw_path, str) or not Path(raw_path).is_absolute():
            raise BindingError(f"portfolio project[{index}] room_path must be absolute")
        source_room_path = Path(raw_path)
        try:
            relative = source_room_path.relative_to(source_projects_root)
        except ValueError as exc:
            raise BindingError(f"portfolio project[{index}] room escapes the native run root") from exc
        if len(relative.parts) != 2 or relative.parts[-1] != "room":
            raise BindingError(f"portfolio project[{index}] room must be projects/<lane>/room")
        room_path = _checked_dir(projects_root.joinpath(*relative.parts), f"portfolio project[{index}] room")
        project_roots.append(room_path)
        other_room = _load_json(room_path / "room.json", f"portfolio project[{index}] room.json")
        other_state = _load_json(room_path / "state.json", f"portfolio project[{index}] state.json")
        _load_json(room_path / "auth-queue.json", f"portfolio project[{index}] auth-queue.json")
        _checked_file(room_path / "log.jsonl", f"portfolio project[{index}] log.jsonl")
        active = other_state.get("active_sprint")
        if active is not None:
            _safe_id(active, f"portfolio project[{index}] active_sprint")
            other_sprint = room_path / "sprints" / active
            _load_json(other_sprint / "sprint.json", f"portfolio project[{index}] sprint.json")
            _load_json(other_sprint / "RESULT.json", f"portfolio project[{index}] RESULT.json")
        if other_room.get("room_id") != project.get("room_id"):
            raise BindingError(f"portfolio project[{index}] room_id mismatch")
        if project.get("room_id") == row["room_id"] and project.get("sprint_id") == row["sprint_id"]:
            matches.append((index, room_path))
    if len(matches) != 1:
        raise BindingError("selector room/sprint must resolve exactly once in the native portfolio")
    selected_index, room = matches[0]
    if rebase_portfolio:
        portfolio = copy.deepcopy(portfolio)
        for index, room_path in enumerate(project_roots):
            portfolio["projects"][index]["room_path"] = str(room_path)
        _atomic_json(portfolio_dir / "portfolio-run.json", portfolio)
    project = portfolio["projects"][selected_index]

    room_doc = _load_json(room / "room.json", "native room.json")
    state = _load_json(room / "state.json", "native state.json")
    _load_json(room / "auth-queue.json", "native auth-queue.json")
    _checked_file(room / "log.jsonl", "native room log")
    if room_doc.get("room_id") != row["room_id"]:
        raise BindingError("native room_id mismatch")
    if state.get("active_sprint") != row["sprint_id"]:
        raise BindingError("native active_sprint mismatch")
    sprint_dir = _checked_dir(room / "sprints" / row["sprint_id"], "selected native sprint")
    sprint = _load_json(sprint_dir / "sprint.json", "native sprint.json")
    result_path = sprint_dir / "RESULT.json"
    result = _load_json(result_path, "native RESULT.json")
    if sprint.get("room_id") != row["room_id"] or sprint.get("sprint_id") != row["sprint_id"]:
        raise BindingError("native sprint identity mismatch")
    if result.get("sprint_id") != row["sprint_id"]:
        raise BindingError("native RESULT sprint identity mismatch")
    if sprint.get("base_ref") != room_doc.get("project", {}).get("canonical_ref"):
        raise BindingError("native sprint base_ref differs from room canonical_ref")
    if state.get("canonical_ref") != room_doc.get("project", {}).get("canonical_ref"):
        raise BindingError("native state canonical_ref differs from room canonical_ref")
    landing = result.get("landing")
    if not isinstance(landing, dict) or landing.get("base_ref") != sprint.get("base_ref"):
        raise BindingError("native RESULT landing base_ref mismatch")
    _sha40(landing.get("result_ref"), "native RESULT landing.result_ref")

    output_relative = _binding_output(row["binding_output"])
    binding_path = sprint_dir.joinpath(*PurePosixPath(output_relative).parts)
    if require_binding:
        _checked_file(binding_path, "native binding artifact")

    roots = (portfolio_dir, *project_roots)
    for index, root in enumerate(roots):
        _tree_files(root, f"native snapshot root[{index}]")
    return _NativeContext(
        run_root, portfolio_dir, portfolio, project, room, room_doc, state,
        sprint_dir, sprint, result_path, result, binding_path,
    )


def _verify_native_binding(
    row: dict[str, Any],
    context: _NativeContext,
    binding: dict[str, Any],
    binding_digest: str,
) -> None:
    if row["sha256"] != binding_digest:
        raise BindingError("selector digest does not match native binding artifact")
    if binding["package_id"] != row["package_id"]:
        raise BindingError("binding package_id differs from selector")
    expected_native = {field: row[field] for field in NATIVE_FIELD_NAMES}
    if binding["native"] != expected_native:
        raise BindingError("binding native identity differs from selector")

    outputs = context.result.get("outputs")
    if not isinstance(outputs, list):
        raise BindingError("native RESULT outputs must be an array")
    matches = [item for item in outputs if isinstance(item, dict) and item.get("path") == row["binding_output"]]
    if len(matches) != 1:
        raise BindingError("native RESULT must attach the selected binding exactly once")
    output = matches[0]
    expected = {
        "kind": "portable-native-binding",
        "path": row["binding_output"],
        "digest": f"sha256:{binding_digest}",
        "media_type": "application/json",
        "schema_version": BINDING_SCHEMA,
    }
    if output != expected:
        raise BindingError("native RESULT binding output record differs from the protected contract")

    governance = binding["governance"]
    portfolio_governance = context.portfolio.get("governance")
    room_governance = context.room_doc.get("governance")
    if portfolio_governance != governance or room_governance != governance:
        raise BindingError("native room/portfolio governance differs from binding")
    if context.sprint.get("governance_ref") != governance["ref"]:
        raise BindingError("native sprint governance differs from binding")
    if context.result.get("governance_ref") != governance["ref"]:
        raise BindingError("native RESULT governance differs from binding")


def _snapshot(roots: Sequence[Path]) -> dict[str, _FileFingerprint]:
    snapshot: dict[str, _FileFingerprint] = {}
    for index, root in enumerate(roots):
        for relative, fingerprint in _scan_native_source(root).items():
            snapshot[f"{index}:{relative}"] = fingerprint
    return snapshot


@contextlib.contextmanager
def _governance_export(
    checkout: Path,
    governance: dict[str, Any],
    *,
    runner: GitRunner,
) -> Iterator[Path]:
    """Export the pinned commit without reading or importing checkout worktree files."""

    _checked_dir(checkout, "Frontier checkout")
    head = _git(checkout, ["rev-parse", "HEAD"], runner=runner).decode().strip()
    if head != governance["ref"]:
        raise BindingError("Frontier validator checkout is not at the bound governance commit")
    origin = _git(checkout, ["remote", "get-url", "origin"], runner=runner).decode().strip()
    if _repo_key(origin) != _repo_key(governance["repository"]):
        raise BindingError("Frontier validator checkout origin differs from binding")
    status_output = _git(
        checkout,
        ["status", "--porcelain=v1", "-z", "--untracked-files=all"],
        runner=runner,
    )
    if status_output:
        raise BindingError("Frontier validator checkout is dirty or has untracked files")
    object_type = _git(checkout, ["cat-file", "-t", governance["ref"]], runner=runner).decode().strip()
    if object_type != "commit":
        raise BindingError("bound governance ref is not a commit object")
    _git(
        checkout,
        ["fsck", "--strict", "--no-dangling", "--no-reflogs", governance["ref"]],
        runner=runner,
    )
    raw = _git(
        checkout,
        ["ls-tree", "-r", "-z", "--full-tree", governance["ref"], "--", "frontier_run"],
        runner=runner,
    )
    entries: list[tuple[str, str, PurePosixPath]] = []
    total = 0
    seen: set[str] = set()
    for token in (value for value in raw.split(b"\0") if value):
        try:
            header, raw_path = token.split(b"\t", 1)
            mode, kind, object_id = header.decode("ascii").split(" ")
            relative = PurePosixPath(raw_path.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise BindingError("cannot parse bound governance tree") from exc
        if kind != "blob" or mode not in {"100644", "100755"}:
            raise BindingError(f"governance tree contains a non-regular entry: {relative}")
        if (
            not relative.parts or relative.parts[0] != "frontier_run"
            or any(part in {"", ".", ".."} for part in relative.parts)
            or "\\" in str(relative) or "\x00" in str(relative)
        ):
            raise BindingError(f"governance tree contains an unsafe path: {relative}")
        if relative.suffix.lower() in {".pyc", ".pyo"} or "__pycache__" in relative.parts:
            raise BindingError(f"governance tree must not contain Python bytecode: {relative}")
        if str(relative) in seen:
            raise BindingError(f"duplicate governance tree path: {relative}")
        seen.add(str(relative))
        size_text = _git(checkout, ["cat-file", "-s", object_id], runner=runner).decode().strip()
        try:
            size = int(size_text)
        except ValueError as exc:
            raise BindingError(f"invalid governance blob size for {relative}") from exc
        total += size
        if size < 0 or size > MAX_GOVERNANCE_FILE_BYTES or total > MAX_GOVERNANCE_TOTAL_BYTES:
            raise BindingError("bound governance tree exceeds export size limits")
        entries.append((mode, object_id, relative))
    if len(entries) > MAX_GOVERNANCE_FILES:
        raise BindingError("bound governance tree exceeds the file-count limit")
    if PurePosixPath("frontier_run/__main__.py") not in {item[2] for item in entries}:
        raise BindingError("bound governance commit lacks frontier_run/__main__.py")

    temporary = tempfile.TemporaryDirectory(prefix="frontier-governance-", dir=str(_trusted_temp_parent()))
    export_root = Path(temporary.name)
    os.chmod(export_root, 0o700)
    try:
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        for mode, object_id, relative in entries:
            blob = _git(checkout, ["cat-file", "blob", object_id], runner=runner)
            if len(blob) > MAX_GOVERNANCE_FILE_BYTES:
                raise BindingError(f"governance blob exceeds size limit: {relative}")
            destination = export_root.joinpath(*relative.parts)
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            descriptor = os.open(
                destination,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow,
                0o700 if mode == "100755" else 0o600,
            )
            try:
                _write_all(descriptor, blob)
            finally:
                os.close(descriptor)
        _scan_native_source(export_root / "frontier_run")
        yield export_root
    finally:
        temporary.cleanup()


def _validator_environment() -> dict[str, str]:
    return {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "LANG": "C",
        "LC_ALL": "C",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
        "PYTHONUTF8": "1",
    }


def _invoke_validators(
    checkout: Path,
    room: Path,
    portfolio_dir: Path,
    *,
    runner: ValidatorRunner,
    timeout: int,
) -> None:
    commands = (
        [sys.executable, "-S", "-B", "-m", "frontier_run", "validate", str(room), "--close"],
        [sys.executable, "-S", "-B", "-m", "frontier_run", "validate-run", str(portfolio_dir)],
    )
    for argv in commands:
        try:
            completed = runner(
                argv,
                cwd=checkout,
                env=_validator_environment(),
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=timeout,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise BindingError(f"native Frontier validator failed to execute: {exc}") from exc
        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", "replace")
        if completed.returncode != 0 or stdout.strip() != "VALID":
            detail = stderr.strip() or stdout.strip() or str(completed.returncode)
            raise BindingError(f"native Frontier validator rejected the binding: {detail}")


def _authority_blocks(
    row: dict[str, Any],
    context: _NativeContext,
    binding_digest: str,
    authority: AuthorityAttestation | None,
) -> list[str]:
    blocks: list[str] = []
    if context.result.get("status") != "DONE":
        blocks.append(f"native RESULT status is {context.result.get('status')!r}, not DONE")
    if context.state.get("status") != "CLOSED":
        blocks.append(f"native room state is {context.state.get('status')!r}, not CLOSED")
    if context.portfolio.get("status") != "closed":
        blocks.append(f"native portfolio status is {context.portfolio.get('status')!r}, not closed")
    if context.project.get("status") != "complete":
        blocks.append(f"native portfolio project status is {context.project.get('status')!r}, not complete")
    block_refs = context.portfolio.get("block_refs")
    if not isinstance(block_refs, list):
        blocks.append("native portfolio block_refs is not an array")
    elif block_refs:
        blocks.append("native portfolio has unresolved block_refs")

    if authority is None:
        blocks.append("binding lacks an externally validated PASS authority attestation")
    else:
        expected = AuthorityAttestation(
            package_id=row["package_id"], run_id=row["run_id"], room_id=row["room_id"],
            sprint_id=row["sprint_id"], binding_sha256=binding_digest, verdict="PASS",
        )
        if authority != expected:
            blocks.append("external authority attestation does not exactly bind this PASS candidate")
    return list(dict.fromkeys(blocks))


def inspect_native_binding(
    package_id: str,
    *,
    portable_root: Path = ROOT,
    environ: Mapping[str, str] | None = None,
    authority: AuthorityAttestation | None = None,
    git_runner: GitRunner = subprocess.run,
    validator_runner: ValidatorRunner = subprocess.run,
    timeout: int = 30,
) -> BindingReport:
    """Verify one package binding and report integrity separately from authority."""

    digest: str | None = None
    native_snapshot: _PrivateNativeSnapshot | None = None
    try:
        _safe_id(package_id, "package_id")
        portable_root = portable_root.absolute()
        selector = _selector_document(portable_root / Path(SELECTOR_REL), allow_open=False)
        row = _selector_row(selector, package_id)
        run_root, checkout = _resolve_environment(environ or os.environ)
        native_snapshot = _copy_native_tree(run_root)
        context = _native_context(
            row,
            native_snapshot.root,
            require_binding=True,
            source_run_root=run_root,
            rebase_portfolio=True,
        )
        raw_binding = _read_regular_bytes(
            context.binding_path, "native binding artifact", maximum=MAX_JSON_BYTES,
        )
        digest = _sha256_bytes(raw_binding)
        binding = _binding_document(_loads_json(raw_binding, "native binding artifact"))
        _verify_native_binding(row, context, binding, digest)

        governance_ref, expected_sources, expected_publication = _source_contract(portable_root)
        if binding["sources"] != expected_sources:
            raise BindingError("binding sources differ from sources.lock.json")
        expected_governance = {
            "repository": expected_sources["frontier_run"]["repository"],
            "ref": governance_ref,
        }
        if binding["governance"] != expected_governance:
            raise BindingError("binding governance differs from sources.lock.json")
        if binding["portable"]["publication_path"] != expected_publication:
            raise BindingError("binding publication path differs from sources.lock.json")
        facts = _verify_portable(binding, expected_sources, portable_root, runner=git_runner)
        with _governance_export(checkout, binding["governance"], runner=git_runner) as export_root:
            before = _snapshot((native_snapshot.root, export_root / "frontier_run"))
            before_manifest = facts.manifest_sha256
            _invoke_validators(
                export_root, context.room, context.portfolio_dir,
                runner=validator_runner, timeout=timeout,
            )
            after = _snapshot((native_snapshot.root, export_root / "frontier_run"))
            if before != after:
                raise BindingError("private native snapshot or governance export changed during validation")
        post_dirty = _git_status(facts.repo_root, facts.publication_path, runner=git_runner)
        if post_dirty:
            raise BindingError(f"portable publication changed during native validation: {post_dirty}")
        post_manifest, post_files = _manifest(
            portable_root, facts.repo_root, facts.publication_path, runner=git_runner,
        )
        if before_manifest != post_manifest or facts.manifest_files != post_files:
            raise BindingError("portable files changed during native validation")
        blocks = _authority_blocks(row, context, digest, authority)
        _verify_native_source_unchanged(native_snapshot)
        return BindingReport((), tuple(blocks), digest)
    except BindingError as exc:
        return BindingReport((str(exc),), (), digest)
    finally:
        if native_snapshot is not None:
            native_snapshot.cleanup()


def _generation_binding(
    package_id: str,
    row: dict[str, Any],
    facts: _PortableFacts,
    governance_ref: str,
    expected_sources: dict[str, dict[str, str]],
) -> dict[str, Any]:
    return {
        "schema_version": BINDING_SCHEMA,
        "program_id": PROGRAM_ID,
        "package_id": package_id,
        "portable": {
            "repository": expected_sources["frontier_run"]["repository"],
            "publication_path": facts.publication_path,
            "content_commit": facts.head,
            "git_tree": facts.git_tree,
            "manifest_algorithm": MANIFEST_SCHEMA,
            "manifest_sha256": facts.manifest_sha256,
            "excluded_paths": [str(SELECTOR_REL)],
        },
        "governance": {
            "repository": expected_sources["frontier_run"]["repository"],
            "ref": governance_ref,
        },
        "sources": expected_sources,
            "native": {field: row[field] for field in NATIVE_FIELD_NAMES},
    }


def generate_binding(
    package_id: str,
    *,
    portable_root: Path = ROOT,
    environ: Mapping[str, str] | None = None,
    git_runner: GitRunner = subprocess.run,
) -> str:
    """Generate, attach, and select a binding; commit the selector afterward."""

    _safe_id(package_id, "package_id")
    portable_root = portable_root.absolute()
    selector_path = portable_root / Path(SELECTOR_REL)
    selector = _selector_document(selector_path, allow_open=True)
    row = _selector_row(selector, package_id)
    if row["sha256"] != "OPEN":
        raise BindingError("generation requires the selector digest to be OPEN")
    run_root, _checkout = _resolve_environment(environ or os.environ)
    native_snapshot = _copy_native_tree(run_root)
    try:
        context = _native_context(
            row,
            native_snapshot.root,
            require_binding=False,
            source_run_root=run_root,
            rebase_portfolio=True,
        )
        if context.binding_path.exists():
            raise BindingError("refusing to overwrite an existing native binding artifact")
        outputs = context.result.get("outputs")
        if not isinstance(outputs, list):
            raise BindingError("native RESULT outputs must be an array")
        if any(isinstance(item, dict) and item.get("path") == row["binding_output"] for item in outputs):
            raise BindingError("native RESULT already contains the binding output path")

        facts = _portable_facts(portable_root, runner=git_runner, allow_selector_dirty=True)
        governance_ref, expected_sources, expected_publication = _source_contract(portable_root)
        if _repo_key(facts.repository) != _repo_key(expected_sources["frontier_run"]["repository"]):
            raise BindingError("portable Git origin differs from sources.lock.json")
        if facts.publication_path != expected_publication:
            raise BindingError("executing publication path differs from sources.lock.json")
        expected_governance = {
            "repository": expected_sources["frontier_run"]["repository"],
            "ref": governance_ref,
        }
        if context.portfolio.get("governance") != expected_governance:
            raise BindingError("native portfolio governance differs from sources.lock.json")
        if context.room_doc.get("governance") != expected_governance:
            raise BindingError("native room governance differs from sources.lock.json")
        if context.sprint.get("governance_ref") != governance_ref or context.result.get("governance_ref") != governance_ref:
            raise BindingError("native sprint/result governance differs from sources.lock.json")

        binding = _generation_binding(package_id, row, facts, governance_ref, expected_sources)
        _binding_document(binding)
        binding_raw = _json_bytes(binding)
        digest = _sha256_bytes(binding_raw)

        new_result = copy.deepcopy(context.result)
        new_result["outputs"].append({
            "kind": "portable-native-binding",
            "path": row["binding_output"],
            "digest": f"sha256:{digest}",
            "media_type": "application/json",
            "schema_version": BINDING_SCHEMA,
        })
        new_selector = copy.deepcopy(selector)
        new_row = _selector_row(new_selector, package_id)
        new_row["sha256"] = digest
        _selector_document_from_value(new_selector, allow_open=False)

        _verify_native_source_unchanged(native_snapshot)
        original_binding = run_root / context.binding_path.relative_to(native_snapshot.root)
        original_result = run_root / context.result_path.relative_to(native_snapshot.root)
        if original_binding.exists():
            raise BindingError("refusing to overwrite an existing native binding artifact")
        _checked_dir(original_binding.parent, "native binding output directory")
        _checked_file(original_result, "native source RESULT.json")
        _atomic_json(original_binding, binding)
        _atomic_json(original_result, new_result)
        _atomic_json(selector_path, new_selector)
        return digest
    finally:
        native_snapshot.cleanup()


def _selector_document_from_value(value: dict[str, Any], *, allow_open: bool) -> dict[str, Any]:
    """Validate a selector already in memory without weakening file checks."""
    _exact_fields(value, SELECTOR_FIELDS, "selector")
    if value.get("schema_version") != SELECTOR_SCHEMA or value.get("program_id") != PROGRAM_ID:
        raise BindingError("selector identity mismatch")
    rows = value.get("bindings")
    if not isinstance(rows, list) or not rows:
        raise BindingError("selector bindings must be a non-empty array")
    seen: set[str] = set()
    for index, raw in enumerate(rows):
        row = _exact_fields(raw, SELECTOR_ROW_FIELDS, f"selector.bindings[{index}]")
        package = _safe_id(row.get("package_id"), f"selector.bindings[{index}].package_id")
        if package in seen:
            raise BindingError(f"duplicate selector package_id: {package}")
        seen.add(package)
        for field in ("run_id", "room_id", "sprint_id"):
            _safe_id(row.get(field), f"selector.bindings[{index}].{field}")
        _binding_output(row.get("binding_output"))
        _sha256(row.get("sha256"), f"selector.bindings[{index}].sha256", allow_open=allow_open)
    _assert_no_host_paths(value, "selector")
    return value


def _print_report(report: BindingReport) -> int:
    for error in report.integrity_errors:
        print(f"ERROR {error}")
    for block in report.authority_blocks:
        print(f"BLOCKED {block}")
    if report.integrity_errors:
        print("INVALID native binding")
        return 1
    if report.authority_blocks:
        print("VALID integrity; NOT AUTHORIZED")
        return 2
    print("READY native binding")
    return 0


def _print_json_report(report: BindingReport) -> int:
    payload = {
        "schema_version": "bildingblocks-lim/native-binding-report-v1",
        "integrity_errors": list(report.integrity_errors),
        "authority_blocks": list(report.authority_blocks),
        "binding_sha256": report.binding_sha256,
        "release_ready": report.release_ready,
    }
    sys.stdout.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
    if report.integrity_errors:
        return 1
    if report.authority_blocks:
        return 2
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    status_parser = sub.add_parser("status", help="verify integrity and report authority blockers")
    status_parser.add_argument("package_id")
    status_json_parser = sub.add_parser(
        "status-json", help="emit one strict machine-readable integrity/authority report"
    )
    status_json_parser.add_argument("package_id")
    generate_parser = sub.add_parser("generate", help="generate/attach a binding and update its OPEN selector")
    generate_parser.add_argument("package_id")
    args = parser.parse_args(argv)
    if args.command == "status":
        return _print_report(inspect_native_binding(args.package_id))
    if args.command == "status-json":
        return _print_json_report(inspect_native_binding(args.package_id))
    if args.command == "generate":
        try:
            digest = generate_binding(args.package_id)
        except BindingError as exc:
            print(f"ERROR {exc}", file=sys.stderr)
            return 1
        print(f"GENERATED sha256={digest}")
        print(f"Commit only {SELECTOR_REL} in the portable publication before operational verification.")
        return 0
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
