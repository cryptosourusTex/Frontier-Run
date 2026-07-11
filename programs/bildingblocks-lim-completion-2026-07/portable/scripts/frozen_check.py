#!/usr/bin/env python3
"""Fail-closed dispatcher for frontier-owned acceptance adapters.

This script does not claim to create a sandbox. It will execute an adapter only when
an external controlled runner explicitly attests that network is disabled and
credentials are absent, and only after the matrix and oracle lock are frozen.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "frontier/ACCEPTANCE_MATRIX.json"
LOCK = ROOT / "frontier/ORACLE_LOCK.json"
PHASES = {"baseline_red", "positive", "negative", "candidate", "full_suite"}


def load(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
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


def blocked(reason: str) -> int:
    print(f"BLOCKED frozen check: {reason}")
    return 2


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
        path = ROOT / rel
        if path.is_symlink() or not path.is_file():
            return blocked(f"oracle artifact is missing or symlinked: {rel}")
        if sha256(path) != artifact.get("sha256"):
            return blocked(f"oracle artifact digest mismatch: {rel}")

    if matrix.get("status") != "frozen":
        return blocked("acceptance matrix is provisional")
    if lock.get("state") != "frozen":
        return blocked("oracle lock is provisional")

    locked_paths: set[str] = set()
    for artifact in lock.get("artifacts", []):
        if not isinstance(artifact, dict):
            return blocked("oracle lock contains a malformed artifact")
        rel = safe_rel(artifact.get("path"))
        if rel is None:
            return blocked("oracle lock contains an unsafe artifact path")
        path = ROOT / rel
        if path.is_symlink() or not path.is_file() or sha256(path) != artifact.get("sha256"):
            return blocked(f"oracle lock mismatch: {rel}")
        locked_paths.add(rel)

    adapter_rel = safe_rel(row.get("runner_adapter"))
    if adapter_rel is None or not adapter_rel.startswith("frontier/runners/"):
        return blocked(f"{args.check_id} runner adapter is OPEN or unsafe")
    if adapter_rel not in locked_paths:
        return blocked(f"runner adapter is not in the oracle lock: {adapter_rel}")
    adapter = ROOT / adapter_rel
    if adapter.is_symlink() or not adapter.is_file():
        return blocked(f"runner adapter is missing or symlinked: {adapter_rel}")

    required_envelope = {
        "WORKROOM_CONTROLLED_RUNNER": "1",
        "WORKROOM_NETWORK_DISABLED": "1",
        "WORKROOM_CREDENTIALS_ABSENT": "1",
    }
    for name, expected in required_envelope.items():
        if os.environ.get(name) != expected:
            return blocked(f"controlled-runner envelope missing {name}={expected}")

    allowed_env = {
        name: value for name, value in os.environ.items()
        if name in {"PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "PYTHONPATH"}
        or name.startswith("WORKROOM_REPO_")
        or name in required_envelope
    }
    completed = subprocess.run(
        [sys.executable, str(adapter), "--check", args.check_id, "--phase", args.phase],
        cwd=ROOT,
        env=allowed_env,
        check=False,
    )
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
