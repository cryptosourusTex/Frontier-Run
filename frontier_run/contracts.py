from __future__ import annotations

import csv
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOM_SCHEMA = "frontier-run/room-v1"
STATE_SCHEMA = "frontier-run/state-v1"
SPRINT_SCHEMA = "frontier-run/sprint-v1"
RESULT_SCHEMA = "frontier-run/result-v1"
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
PLACEHOLDER = re.compile(r"<[^>]+>|\b(?:TODO|TBD)\b", re.IGNORECASE)

PERSISTENT_FILES = ("room.json", "state.json", "auth-queue.json", "log.jsonl")
SPRINT_FILES = (
    "sprint.json",
    "MISSION.md",
    "CONSTRAINTS.md",
    "OUTPUT_CONTRACT.md",
    "RESULT.json",
    "TOKENS.csv",
)


class ContractError(ValueError):
    """Raised when a room violates its executable contract."""


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ContractError(f"{path} must contain a JSON object")
    return value


def _require_sha(value: Any, label: str) -> str:
    if not isinstance(value, str) or not FULL_SHA.fullmatch(value):
        raise ContractError(f"{label} must be an immutable 40-character lowercase commit SHA")
    return value


def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{label} must be non-empty text")
    return value


def _contains_placeholder(value: Any) -> bool:
    if isinstance(value, str):
        return bool(PLACEHOLDER.search(value))
    if isinstance(value, list):
        return any(_contains_placeholder(item) for item in value)
    if isinstance(value, dict):
        return any(_contains_placeholder(item) for item in value.values())
    return False


def _paths_overlap(left: str, right: str) -> bool:
    left_path = Path(left).expanduser().resolve(strict=False)
    right_path = Path(right).expanduser().resolve(strict=False)
    return left_path == right_path or left_path in right_path.parents or right_path in left_path.parents


def discover_governance_ref() -> str:
    root = Path(__file__).resolve().parents[1]
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ContractError("cannot discover Frontier Run commit; pass --governance-ref") from exc
    return _require_sha(completed.stdout.strip(), "governance ref")


def init_room(
    project_dir: Path,
    *,
    project_name: str,
    repository: str,
    project_ref: str,
    canonical_path: str,
    governance_ref: str,
    governance_repository: str = "https://github.com/CryptosourusTex/Frontier-Run",
    regime: str = "engineering",
) -> Path:
    project_ref = _require_sha(project_ref, "project ref")
    governance_ref = _require_sha(governance_ref, "governance ref")
    room = project_dir / "room"
    if room.exists() and any(room.iterdir()):
        raise ContractError(f"refusing to overwrite non-empty room: {room}")
    room.mkdir(parents=True, exist_ok=True)
    (room / "sprints").mkdir()

    room_id = re.sub(r"[^a-z0-9]+", "-", project_name.lower()).strip("-")
    if not room_id:
        raise ContractError("project name must produce a non-empty room id")

    _write_json(
        room / "room.json",
        {
            "schema_version": ROOM_SCHEMA,
            "room_id": room_id,
            "project": {
                "name": project_name,
                "repository": repository,
                "canonical_ref": project_ref,
                "canonical_path": str(Path(canonical_path).expanduser().resolve(strict=False)),
            },
            "governance": {
                "repository": governance_repository,
                "ref": governance_ref,
            },
            "regime": {"primary": regime, "invariants": []},
            "reserved_actions": ["merge", "deploy", "enable", "publish", "accept-policy"],
        },
    )
    _write_json(
        room / "state.json",
        {
            "schema_version": STATE_SCHEMA,
            "updated_at": _now(),
            "status": "READY",
            "active_sprint": None,
            "canonical_ref": project_ref,
            "next_step": "Initialize a sprint",
        },
    )
    _write_json(room / "auth-queue.json", {"schema_version": "frontier-run/auth-queue-v1", "items": []})
    (room / "log.jsonl").write_text(
        json.dumps({"at": _now(), "event": "room_initialized", "project_ref": project_ref}) + "\n",
        encoding="utf-8",
    )
    return room


def init_sprint(
    room: Path,
    *,
    sprint_id: str,
    objective: str,
    success_criterion: str,
    isolation_mode: str,
    work_path: str,
    branch: str,
) -> Path:
    room_data = _read_json(room / "room.json")
    state = _read_json(room / "state.json")
    if state.get("active_sprint"):
        raise ContractError("close or clear the active sprint before initializing another")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", sprint_id):
        raise ContractError("sprint id may contain only letters, digits, dot, underscore, and hyphen")
    if isolation_mode not in {"git_worktree", "sandbox"}:
        raise ContractError("isolation mode must be git_worktree or sandbox")

    canonical_path = room_data["project"]["canonical_path"]
    work_path = str(Path(work_path).expanduser().resolve(strict=False))
    if _paths_overlap(canonical_path, work_path):
        raise ContractError("isolated work path must not overlap the canonical checkout")

    sprint_dir = room / "sprints" / sprint_id
    if sprint_dir.exists():
        raise ContractError(f"sprint already exists: {sprint_id}")
    (sprint_dir / "INPUTS").mkdir(parents=True)
    (sprint_dir / "INPUTS" / ".gitkeep").write_text("", encoding="utf-8")

    sprint = {
        "schema_version": SPRINT_SCHEMA,
        "sprint_id": sprint_id,
        "room_id": room_data["room_id"],
        "governance_ref": room_data["governance"]["ref"],
        "base_ref": room_data["project"]["canonical_ref"],
        "objective": objective,
        "success_criterion": success_criterion,
        "isolation": {
            "mode": isolation_mode,
            "canonical_path": canonical_path,
            "work_path": work_path,
            "branch": branch,
            "clean_at_start": True,
        },
        "status": "READY",
    }
    _write_json(sprint_dir / "sprint.json", sprint)
    (sprint_dir / "MISSION.md").write_text(
        f"# Mission\n\nObjective: {objective}\n\nSuccess criterion: {success_criterion}\n",
        encoding="utf-8",
    )
    (sprint_dir / "CONSTRAINTS.md").write_text(
        "# Constraints\n\nList regime-grounded invariants and reserved human decisions here.\n",
        encoding="utf-8",
    )
    (sprint_dir / "OUTPUT_CONTRACT.md").write_text(
        "# Output Contract\n\n"
        "Close-out requires a valid RESULT.json, exact landing and base commits, "
        "passing verification evidence, token totals, and a continuation seam when required.\n",
        encoding="utf-8",
    )
    _write_json(
        sprint_dir / "RESULT.json",
        {
            "schema_version": RESULT_SCHEMA,
            "sprint_id": sprint_id,
            "status": "NOT_STARTED",
            "governance_ref": room_data["governance"]["ref"],
            "landing": {
                "repository": room_data["project"]["repository"],
                "branch": branch,
                "base_ref": room_data["project"]["canonical_ref"],
                "result_ref": None,
            },
            "isolation": sprint["isolation"],
            "verification": [],
            "continuation": {"required": False, "frozen_seam": None, "verifier_command": None},
            "tokens": {"input": 0, "output": 0, "total": 0},
            "open_issues": [],
            "reserved_to_human": [],
            "next_step": "Run the framed sprint",
        },
    )
    with (sprint_dir / "TOKENS.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["phase", "model", "tokens_in", "tokens_out", "notes"])

    state.update(
        {
            "updated_at": _now(),
            "status": "ACTIVE",
            "active_sprint": sprint_id,
            "next_step": f"Run sprint {sprint_id}",
        }
    )
    _write_json(room / "state.json", state)
    with (room / "log.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"at": _now(), "event": "sprint_initialized", "sprint_id": sprint_id}) + "\n")
    return sprint_dir


def _validate_token_log(sprint_dir: Path, result: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    try:
        with (sprint_dir / "TOKENS.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error) as exc:
        return [f"cannot read TOKENS.csv: {exc}"]
    if not rows:
        return ["close-out requires at least one TOKENS.csv data row"]
    tokens_in = 0
    tokens_out = 0
    for index, row in enumerate(rows, 2):
        try:
            row_in = int(row.get("tokens_in", ""))
            row_out = int(row.get("tokens_out", ""))
            if row_in < 0 or row_out < 0:
                raise ValueError
        except (TypeError, ValueError):
            errors.append(f"TOKENS.csv row {index} requires non-negative integer counts")
            continue
        tokens_in += row_in
        tokens_out += row_out
    declared = result.get("tokens", {})
    if not errors and (declared.get("input"), declared.get("output")) != (tokens_in, tokens_out):
        errors.append("RESULT token counts do not match TOKENS.csv")
    return errors


def _validate_sprint(room_data: dict[str, Any], sprint_dir: Path, *, close: bool) -> list[str]:
    errors: list[str] = []
    for name in SPRINT_FILES:
        if not (sprint_dir / name).is_file():
            errors.append(f"missing sprint file: {name}")
    if not (sprint_dir / "INPUTS").is_dir():
        errors.append("missing sprint directory: INPUTS")
    if errors:
        return errors

    try:
        sprint = _read_json(sprint_dir / "sprint.json")
        result = _read_json(sprint_dir / "RESULT.json")
        if sprint.get("schema_version") != SPRINT_SCHEMA:
            errors.append("unsupported sprint schema version")
        if result.get("schema_version") != RESULT_SCHEMA:
            errors.append("unsupported result schema version")
        if sprint.get("room_id") != room_data.get("room_id"):
            errors.append("sprint room_id does not match room.json")
        if sprint.get("governance_ref") != room_data["governance"]["ref"]:
            errors.append("sprint governance_ref does not match room.json")
        if sprint.get("base_ref") != room_data["project"]["canonical_ref"]:
            errors.append("sprint base_ref does not match room.json")
        for field in ("objective", "success_criterion"):
            try:
                value = _require_text(sprint.get(field), f"sprint {field}")
                if _contains_placeholder(value):
                    errors.append(f"sprint {field} contains a placeholder")
            except ContractError as exc:
                errors.append(str(exc))

        isolation = sprint.get("isolation", {})
        if isolation.get("mode") not in {"git_worktree", "sandbox"}:
            errors.append("sprint isolation mode must be git_worktree or sandbox")
        if isolation.get("clean_at_start") is not True:
            errors.append("sprint must assert clean_at_start")
        if isolation.get("canonical_path") != room_data["project"]["canonical_path"]:
            errors.append("sprint canonical_path does not match room.json")
        try:
            if _paths_overlap(isolation["canonical_path"], isolation["work_path"]):
                errors.append("isolated work path overlaps canonical checkout")
        except (KeyError, TypeError):
            errors.append("sprint isolation paths are incomplete")

        if close:
            errors.extend(_validate_close_result(room_data, sprint, result))
            errors.extend(_validate_token_log(sprint_dir, result))
    except (ContractError, KeyError, TypeError) as exc:
        errors.append(str(exc))
    return errors


def _validate_close_result(
    room_data: dict[str, Any], sprint: dict[str, Any], result: dict[str, Any]
) -> list[str]:
    errors: list[str] = []
    if result.get("status") not in {"DONE", "PARTIAL"}:
        errors.append("close-out status must be DONE or PARTIAL")
    if result.get("governance_ref") != room_data["governance"]["ref"]:
        errors.append("result governance_ref does not match the pinned room governance")
    if result.get("sprint_id") != sprint.get("sprint_id"):
        errors.append("result sprint_id does not match sprint.json")
    if _contains_placeholder(result):
        errors.append("result contains unresolved placeholders")

    landing = result.get("landing", {})
    try:
        _require_text(landing.get("repository"), "landing repository")
        _require_text(landing.get("branch"), "landing branch")
        _require_sha(landing.get("base_ref"), "landing base_ref")
        _require_sha(landing.get("result_ref"), "landing result_ref")
    except ContractError as exc:
        errors.append(str(exc))
    if landing.get("base_ref") != sprint.get("base_ref"):
        errors.append("landing base_ref does not match sprint base_ref")

    if result.get("isolation") != sprint.get("isolation"):
        errors.append("result isolation evidence does not match sprint.json")

    verification = result.get("verification")
    if not isinstance(verification, list) or not verification:
        errors.append("close-out requires at least one verification record")
    else:
        for index, gate in enumerate(verification):
            if not isinstance(gate, dict) or gate.get("outcome") != "passed":
                errors.append(f"verification[{index}] must have outcome passed")
                continue
            for field in ("name", "command", "evidence"):
                if not gate.get(field):
                    errors.append(f"verification[{index}] missing {field}")

    continuation = result.get("continuation", {})
    if continuation.get("required") is True:
        if not continuation.get("frozen_seam") or not continuation.get("verifier_command"):
            errors.append("required continuation needs a frozen_seam and verifier_command")

    tokens = result.get("tokens", {})
    if not all(isinstance(tokens.get(key), int) and tokens[key] >= 0 for key in ("input", "output", "total")):
        errors.append("token totals must be non-negative integers")
    elif tokens["total"] != tokens["input"] + tokens["output"]:
        errors.append("token total must equal input plus output")
    if not result.get("next_step"):
        errors.append("close-out requires an immediate next_step")
    return errors


def validate_room(room: Path, *, close: bool = False) -> list[str]:
    room = room.resolve(strict=False)
    errors: list[str] = []
    for name in PERSISTENT_FILES:
        if not (room / name).is_file():
            errors.append(f"missing room file: {name}")
    if errors:
        return errors

    try:
        room_data = _read_json(room / "room.json")
        state = _read_json(room / "state.json")
        queue = _read_json(room / "auth-queue.json")
        if room_data.get("schema_version") != ROOM_SCHEMA:
            errors.append("unsupported room schema version")
        if state.get("schema_version") != STATE_SCHEMA:
            errors.append("unsupported state schema version")
        if queue.get("schema_version") != "frontier-run/auth-queue-v1":
            errors.append("unsupported auth queue schema version")
        _require_sha(room_data.get("governance", {}).get("ref"), "room governance ref")
        _require_sha(room_data.get("project", {}).get("canonical_ref"), "project canonical ref")
        if state.get("canonical_ref") != room_data["project"]["canonical_ref"]:
            errors.append("state canonical_ref does not match room.json")
        if not isinstance(queue.get("items"), list):
            errors.append("auth-queue items must be a list")
        active_sprint = state.get("active_sprint")
        if active_sprint:
            errors.extend(_validate_sprint(room_data, room / "sprints" / active_sprint, close=close))
        elif close:
            errors.append("cannot close a room without an active sprint")
    except (ContractError, KeyError, TypeError) as exc:
        errors.append(str(exc))

    try:
        for line_number, line in enumerate((room / "log.jsonl").read_text(encoding="utf-8").splitlines(), 1):
            if line.strip():
                json.loads(line)
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"invalid log.jsonl: {exc}")
    return errors
