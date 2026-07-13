from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .cohort import validate_sprint_graph
from .contracts import ContractError, FULL_SHA, _read_json, _write_json, validate_room


PORTFOLIO_SCHEMA = "frontier-run/portfolio-run-v1"
RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
PROJECT_STATUSES = {"queued", "active", "blocked", "complete"}


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def init_portfolio_run(run_dir: Path, *, run_id: str, governance_ref: str) -> Path:
    if not RUN_ID.fullmatch(run_id):
        raise ContractError("run id may contain only letters, digits, dot, underscore, and hyphen")
    if not FULL_SHA.fullmatch(governance_ref):
        raise ContractError("governance ref must be an immutable 40-character commit SHA")
    if run_dir.exists() and any(run_dir.iterdir()):
        raise ContractError(f"refusing to overwrite non-empty run directory: {run_dir}")
    run_dir.mkdir(parents=True, exist_ok=True)
    _write_json(
        run_dir / "portfolio-run.json",
        {
            "schema_version": PORTFOLIO_SCHEMA,
            "run_id": run_id,
            "governance": {
                "repository": "https://github.com/CryptosourusTex/Frontier-Run",
                "ref": governance_ref,
            },
            "status": "planned",
            "projects": [],
            "block_refs": [],
        },
    )
    (run_dir / "log.jsonl").write_text(
        json.dumps({"at": _now(), "event": "portfolio_run_initialized", "run_id": run_id}) + "\n",
        encoding="utf-8",
    )
    return run_dir


def add_room(run_dir: Path, *, room: Path, priority: int) -> dict[str, Any]:
    if priority < 1:
        raise ContractError("priority must be a positive integer")
    run_path = run_dir / "portfolio-run.json"
    document = _read_json(run_path)
    room = room.resolve(strict=False)
    errors = validate_room(room)
    if errors:
        raise ContractError("room is invalid: " + "; ".join(errors))
    room_data = _read_json(room / "room.json")
    state = _read_json(room / "state.json")
    if not state.get("active_sprint"):
        raise ContractError("room must have an active sprint before it can join a portfolio run")
    if room_data["governance"]["ref"] != document.get("governance", {}).get("ref"):
        raise ContractError("room and portfolio run must pin the same Frontier Run commit")
    projects = document.get("projects", [])
    if any(item.get("room_id") == room_data["room_id"] for item in projects):
        raise ContractError(f"room already exists in run: {room_data['room_id']}")
    if any(item.get("priority") == priority for item in projects):
        raise ContractError(f"priority already exists in run: {priority}")
    projects.append(
        {
            "room_id": room_data["room_id"],
            "room_path": str(room),
            "sprint_id": state["active_sprint"],
            "priority": priority,
            "status": "queued",
        }
    )
    projects.sort(key=lambda item: item["priority"])
    _write_json(run_path, document)
    with (run_dir / "log.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {"at": _now(), "event": "room_added", "room_id": room_data["room_id"], "priority": priority}
            )
            + "\n"
        )
    return document


def validate_portfolio_run(run_dir: Path) -> list[str]:
    errors: list[str] = []
    try:
        document = _read_json(run_dir / "portfolio-run.json")
    except ContractError as exc:
        return [str(exc)]
    if not (run_dir / "log.jsonl").is_file():
        errors.append("missing portfolio log.jsonl")
    if document.get("schema_version") != PORTFOLIO_SCHEMA:
        errors.append("unsupported portfolio run schema")
    governance_ref = document.get("governance", {}).get("ref")
    if not isinstance(governance_ref, str) or not FULL_SHA.fullmatch(governance_ref):
        errors.append("portfolio governance ref must be an immutable commit SHA")
    if document.get("status") not in {"planned", "active", "closed"}:
        errors.append("invalid portfolio run status")
    projects = document.get("projects")
    if not isinstance(projects, list):
        return errors + ["portfolio projects must be a list"]
    room_ids: set[str] = set()
    priorities: set[int] = set()
    rooms: dict[str, tuple[Path, dict[str, Any]]] = {}
    for index, project in enumerate(projects):
        if not isinstance(project, dict):
            errors.append(f"project[{index}] must be an object")
            continue
        room_id = project.get("room_id")
        priority = project.get("priority")
        if room_id in room_ids:
            errors.append(f"duplicate room_id: {room_id}")
        room_ids.add(room_id)
        if not isinstance(priority, int) or priority < 1:
            errors.append(f"project[{index}] priority must be positive")
        elif priority in priorities:
            errors.append(f"duplicate priority: {priority}")
        priorities.add(priority)
        if project.get("status") not in PROJECT_STATUSES:
            errors.append(f"project[{index}] has invalid status")
        try:
            room_path = Path(project["room_path"]).resolve(strict=False)
        except (KeyError, TypeError):
            errors.append(f"project[{index}] room_path is required")
            continue
        room_errors = validate_room(room_path)
        if room_errors:
            errors.append(f"room {room_id} invalid: {'; '.join(room_errors)}")
            continue
        room_data = _read_json(room_path / "room.json")
        state = _read_json(room_path / "state.json")
        if room_data.get("room_id") != room_id:
            errors.append(f"project[{index}] room_id does not match its room")
        if room_data.get("governance", {}).get("ref") != governance_ref:
            errors.append(f"room {room_id} governance ref differs from portfolio run")

        graph_enabled = isinstance(project.get("sprints"), list)
        # READY transition compatibility (ARCHITECTURE.md section 3): a
        # graph-enabled project may have state.active_sprint == null while
        # READY and project.sprint_id already names the next dependency-ready
        # planned node. ACTIVE/CLOSED and every legacy (non-graph) project
        # keep the original strict equality unconditionally.
        ready_graph_tick = graph_enabled and state.get("status") == "READY" and state.get("active_sprint") is None
        if not ready_graph_tick and state.get("active_sprint") != project.get("sprint_id"):
            errors.append(f"room {room_id} active sprint differs from portfolio run")

        if graph_enabled:
            errors.extend(f"project[{index}]: {error}" for error in validate_sprint_graph(project))

        rooms[str(room_id)] = (room_path, _read_json(room_path / "auth-queue.json"))

    block_refs = document.get("block_refs")
    if not isinstance(block_refs, list):
        errors.append("block_refs must be a list")
    else:
        seen_refs: set[tuple[str, str]] = set()
        for index, block in enumerate(block_refs):
            if not isinstance(block, dict):
                errors.append(f"block_refs[{index}] must be an object")
                continue
            key = (block.get("room_id"), block.get("item_id"))
            if key in seen_refs:
                errors.append(f"duplicate block reference: {key}")
            seen_refs.add(key)
            if key[0] not in rooms:
                errors.append(f"block_refs[{index}] points to an unknown room")
                continue
            queue = rooms[key[0]][1]
            if not any(item.get("id") == key[1] and item.get("status") == "open" for item in queue.get("items", [])):
                errors.append(f"block_refs[{index}] does not resolve to an open room item")
    return errors
