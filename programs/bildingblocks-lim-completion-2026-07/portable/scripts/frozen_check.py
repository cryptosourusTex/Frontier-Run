#!/usr/bin/env python3
"""Fail-closed dispatcher for frontier-owned acceptance adapters.

The normal path requires a globally frozen matrix and oracle lock.  R-A-001 has a
narrow bootstrap path so repository-truth evidence can be checked before the rest
of the program is frozen.  Bootstrap execution proves technical integrity only; it
does not issue a checker verdict, promote source pins, or release worker packets.

This process is not a sandbox.  A separate controlled runner must actually enforce
the network and credential claims carried in the execution envelope.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "frontier/ACCEPTANCE_MATRIX.json"
LOCK = ROOT / "frontier/ORACLE_LOCK.json"
BOOTSTRAP_REL = "frontier/bootstrap/R-A-001.bootstrap-lock.json"
BOOTSTRAP = ROOT / BOOTSTRAP_REL
PHASES = {"baseline_red", "positive", "negative", "candidate", "full_suite"}
BOOTSTRAP_CHECK = "R-A-001"
BOOTSTRAP_ADAPTER = "frontier/runners/r00_source_identity.py"
BOOTSTRAP_SCHEMA = "frontier/bootstrap-lock-v1"
BOOTSTRAP_STATE = "locked_for_bootstrap_execution_only"
GLOBAL_PROVISIONAL_STATE = "provisional_pending_source_pins_and_independent_pass_reviews"
ALLOWED_REPO_ENV = {
    "WORKROOM_REPO_WORKROOM",
    "WORKROOM_REPO_FRONTIER_RUN",
    "WORKROOM_REPO_LIM",
    "WORKROOM_REPO_BILDINGBLOCKS",
}


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load(path: Path) -> dict:
    value = json.loads(
        path.read_text(encoding="utf-8"), object_pairs_hook=_reject_duplicate_keys
    )
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must contain an object")
    return value


def safe_rel(value: object) -> str | None:
    if not isinstance(value, str) or not value or value.startswith(("/", "~")) or "\\" in value:
        return None
    parts = PurePosixPath(value).parts
    if any(part in {"", ".", ".."} for part in parts):
        return None
    return value


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_file(rel: str) -> Path | None:
    """Return a packet-contained, regular, single-link file with no symlink parent."""
    path = ROOT / rel
    current = ROOT
    try:
        root_stat = ROOT.lstat()
        if stat.S_ISLNK(root_stat.st_mode) or not stat.S_ISDIR(root_stat.st_mode):
            return None
        for part in PurePosixPath(rel).parts:
            current = current / part
            item = current.lstat()
            if stat.S_ISLNK(item.st_mode):
                return None
        item = path.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(item.st_mode) or item.st_nlink != 1:
        return None
    try:
        path.resolve(strict=True).relative_to(ROOT.resolve(strict=True))
    except (OSError, ValueError):
        return None
    return path


def blocked(reason: str) -> int:
    print(f"BLOCKED frozen check: {reason}")
    return 2


def _locked_paths(lock: dict, *, label: str) -> tuple[set[str] | None, str | None]:
    artifacts = lock.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        return None, f"{label} has no artifacts"
    locked: set[str] = set()
    for artifact in artifacts:
        if not isinstance(artifact, dict) or set(artifact) != {"path", "sha256"}:
            return None, f"{label} contains a malformed artifact"
        rel = safe_rel(artifact.get("path"))
        if rel is None:
            return None, f"{label} contains an unsafe artifact path"
        if rel in locked:
            return None, f"{label} contains duplicate artifact {rel}"
        path = safe_file(rel)
        if path is None or sha256(path) != artifact.get("sha256"):
            return None, f"{label} mismatch: {rel}"
        locked.add(rel)
    return locked, None


def _row_projection(row: dict) -> dict:
    return {key: value for key, value in row.items() if key != "oracle_artifacts"}


def _bootstrap_paths(matrix: dict, global_lock: dict, row: dict) -> tuple[set[str] | None, str | None]:
    if matrix.get("status") != "provisional":
        return None, "bootstrap requires a provisional acceptance matrix"
    if global_lock.get("state") != GLOBAL_PROVISIONAL_STATE:
        return None, "bootstrap requires the expected provisional global oracle state"
    artifacts = row.get("oracle_artifacts")
    if not isinstance(artifacts, list) or len(artifacts) != 1:
        return None, "R-A-001 bootstrap row must bind exactly one bootstrap lock"
    artifact = artifacts[0]
    if not isinstance(artifact, dict) or set(artifact) != {"path", "sha256"}:
        return None, "R-A-001 bootstrap artifact is malformed"
    if artifact.get("path") != BOOTSTRAP_REL:
        return None, "R-A-001 bootstrap artifact path is not canonical"
    path = safe_file(BOOTSTRAP_REL)
    if path is None or sha256(path) != artifact.get("sha256"):
        return None, "R-A-001 bootstrap lock digest mismatch"
    try:
        bootstrap = load(BOOTSTRAP)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return None, f"invalid R-A-001 bootstrap lock: {exc}"
    exact = {
        "schema_version", "state", "check_id", "matrix_row_projection",
        "artifacts", "success_semantics", "does_not_authorize",
    }
    if set(bootstrap) != exact:
        return None, "R-A-001 bootstrap lock fields are not exact"
    if bootstrap.get("schema_version") != BOOTSTRAP_SCHEMA:
        return None, "R-A-001 bootstrap schema is unsupported"
    if bootstrap.get("state") != BOOTSTRAP_STATE or bootstrap.get("check_id") != BOOTSTRAP_CHECK:
        return None, "R-A-001 bootstrap lock identity/state mismatch"
    if bootstrap.get("matrix_row_projection") != _row_projection(row):
        return None, "R-A-001 matrix row differs from its bootstrap projection"
    if bootstrap.get("success_semantics") != "technical_evidence_valid_not_judged":
        return None, "R-A-001 bootstrap success semantics are unsafe"
    denied = bootstrap.get("does_not_authorize")
    required_denials = {
        "checker_verdict", "source_pin_promotion", "worker_packet_release",
        "merge", "release",
    }
    if not isinstance(denied, list) or set(denied) != required_denials:
        return None, "R-A-001 bootstrap authority denials are incomplete"
    locked, error = _locked_paths(bootstrap, label="R-A-001 bootstrap lock")
    if error:
        return None, error
    assert locked is not None
    if "scripts/frozen_check.py" not in locked:
        return None, "R-A-001 bootstrap does not bind the dispatcher"
    if row.get("runner_adapter") != BOOTSTRAP_ADAPTER or BOOTSTRAP_ADAPTER not in locked:
        return None, "R-A-001 bootstrap adapter is not exact and locked"
    return locked, None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check_id")
    parser.add_argument("phase", choices=sorted(PHASES))
    args = parser.parse_args()

    try:
        matrix = load(MATRIX)
        lock = load(LOCK)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return blocked(str(exc))

    rows = [row for row in matrix.get("checks", []) if isinstance(row, dict) and row.get("id") == args.check_id]
    if len(rows) != 1:
        return blocked(f"{args.check_id} does not identify exactly one matrix row")
    row = rows[0]

    for artifact in row.get("oracle_artifacts", []):
        if not isinstance(artifact, dict):
            return blocked("matrix oracle artifact is malformed")
        rel = safe_rel(artifact.get("path"))
        if rel is None:
            return blocked("matrix oracle artifact path is unsafe")
        path = safe_file(rel)
        if path is None:
            return blocked(f"oracle artifact is missing or symlinked: {rel}")
        if sha256(path) != artifact.get("sha256"):
            return blocked(f"oracle artifact digest mismatch: {rel}")

    if matrix.get("status") == "frozen" and lock.get("state") == "frozen":
        locked_paths, lock_error = _locked_paths(lock, label="oracle lock")
        if lock_error:
            return blocked(lock_error)
        assert locked_paths is not None
    elif args.check_id == BOOTSTRAP_CHECK:
        locked_paths, lock_error = _bootstrap_paths(matrix, lock, row)
        if lock_error:
            return blocked(lock_error)
        assert locked_paths is not None
    else:
        return blocked("acceptance matrix or oracle lock is provisional")

    adapter_rel = safe_rel(row.get("runner_adapter"))
    if adapter_rel is None or not adapter_rel.startswith("frontier/runners/"):
        return blocked(f"{args.check_id} runner adapter is OPEN or unsafe")
    if adapter_rel not in locked_paths:
        return blocked(f"runner adapter is not in the oracle lock: {adapter_rel}")
    adapter = safe_file(adapter_rel)
    if adapter is None:
        return blocked(f"runner adapter is missing or symlinked: {adapter_rel}")

    required_envelope = {
        "WORKROOM_CONTROLLED_RUNNER": "1",
        "WORKROOM_NETWORK_DISABLED": "1",
        "WORKROOM_CREDENTIALS_ABSENT": "1",
    }
    for name, expected in required_envelope.items():
        if os.environ.get(name) != expected:
            return blocked(f"controlled-runner envelope missing {name}={expected}")

    repo_env: dict[str, str] = {}
    for name in ALLOWED_REPO_ENV:
        value = os.environ.get(name)
        if value is None:
            continue
        path = Path(value)
        if not path.is_absolute() or path.is_symlink() or not path.is_dir():
            return blocked(f"repository envelope path is unsafe: {name}")
        repo_env[name] = str(path.resolve(strict=True))

    try:
        with tempfile.TemporaryDirectory(prefix="frontier-check-") as temp:
            allowed_env = {
                "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
                "HOME": temp,
                "TMPDIR": temp,
                "LANG": os.environ.get("LANG", "C.UTF-8"),
                "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8"),
                "PYTHONNOUSERSITE": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                **required_envelope,
                **repo_env,
            }
            completed = subprocess.run(
                [
                    sys.executable, "-I", "-B", str(adapter),
                    "--check", args.check_id, "--phase", args.phase,
                ],
                cwd=ROOT,
                env=allowed_env,
                stdin=subprocess.DEVNULL,
                check=False,
                timeout=120,
            )
    except subprocess.TimeoutExpired:
        return blocked("runner adapter timed out")
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
