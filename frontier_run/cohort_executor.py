"""The thin run-cohort executor: turns one PlanningEnvelope into mutation.

Design authority: design/run-cohort/ARCHITECTURE.md sections 9 and 11. The
executor contains no routing judgment of its own — decide_room already
computed the Decision; this module only performs (or idempotently records)
the corresponding effect. It never merges, deploys, enables, publishes, or
accepts a result: sealing is not accepting.

Real agent invocation for ROUTE_ARCHITECT, ROUTE_FRONTIER_CODER, and
ROUTE_CONTINUATION is out of scope for this sprint (same reservation as the
judge model: "Do not select or implement a real judge model in this sprint
unless separately authorized" applies by the same reasoning to the doer and
architect models). Those three routes are recorded, not simulated; Arthur or
a human performs the actual work and reports back through the existing,
unchanged frontier-run commands (init-sprint, attach-output, validate).
"""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .cohort import Decision, PlanningEnvelope, RoomDecisionInput, assemble_room_input, walk_cohort
from .contracts import ContractError, _read_json, _write_json, attach_output, validate_room
from .judge import JudgeAdapter, JudgeRequest, reject_if_doer
from .portfolio import validate_portfolio_run


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class ExecutionContext:
    room_path: Path
    run_dir: Path
    project: dict[str, Any]
    judge_adapter: Optional[JudgeAdapter] = None


@dataclass(frozen=True)
class ExecutionRecord:
    room_id: str
    decision: str
    reason: str
    mutated: bool
    closed: bool = False
    auth_item_id: Optional[str] = None
    next_action: str = ""


class ExecutorError(RuntimeError):
    pass


# --------------------------------------------------------------------------
# Idempotent auth-queue / log helpers
# --------------------------------------------------------------------------


def _auth_item_id(
    room_id: str,
    sprint_id: Optional[str],
    candidate_commit: Optional[str],
    reason: str,
    requested_reserved_action: Optional[str],
) -> str:
    return "::".join(
        [
            room_id,
            sprint_id or "-",
            candidate_commit or "-",
            reason,
            requested_reserved_action or "-",
        ]
    )


def _upsert_auth_item(
    room_path: Path,
    *,
    room_id: str,
    sprint_id: Optional[str],
    candidate_commit: Optional[str],
    reason: str,
    requested_reserved_action: Optional[str] = None,
    request: str,
) -> str:
    """Idempotent: replaying the same HALT/UNREACHABLE reuses the open item
    keyed by (room_id, sprint_id, candidate_commit-or-none, reason,
    requested_reserved_action-or-none) and never appends a duplicate."""
    item_id = _auth_item_id(room_id, sprint_id, candidate_commit, reason, requested_reserved_action)
    queue_path = room_path / "auth-queue.json"
    queue = _read_json(queue_path)
    items = queue.setdefault("items", [])
    if any(isinstance(item, dict) and item.get("id") == item_id and item.get("status") == "open" for item in items):
        return item_id
    items.append(
        {
            "id": item_id,
            "status": "open",
            "room_id": room_id,
            "sprint_id": sprint_id,
            "reason": reason,
            "candidate_commit": candidate_commit,
            "reserved_action": requested_reserved_action,
            "request": request,
            "created_at": _now(),
        }
    )
    _write_json(queue_path, queue)
    _append_log(room_path, event="human_block_opened", sprint_id=sprint_id, item_id=item_id, reason=reason)
    return item_id


def _append_log(room_path: Path, **fields: Any) -> None:
    log_path = room_path / "log.jsonl"
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"at": _now(), **fields}) + "\n")


def _write_temp_json(data: dict[str, Any]) -> Path:
    handle = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8")
    try:
        json.dump(data, handle, indent=2)
        handle.write("\n")
    finally:
        handle.close()
    return Path(handle.name)


def _attach_or_replace_orphan(room_path: Path, sprint_dir: Path, artifact: Path, *, kind: str, name: str) -> dict[str, Any]:
    """attach_output physically copies a file before registering it in
    RESULT.json's outputs list; a crash between those two steps leaves an
    orphaned, unregistered file at the destination. A retry that recomputes
    slightly different bytes (any state drift between the crashed attempt
    and the retry) would otherwise hit attach_output's blanket
    "refusing to overwrite existing output" guard and raise uncaught,
    aborting the whole run-cohort pass. Since the destination is confirmed
    unregistered (the caller only reaches here when its own already_attached
    check found nothing in RESULT.outputs), replacing it is safe: nothing
    has validated or depended on its contents yet."""
    try:
        return attach_output(room_path, artifact, kind=kind, name=name)
    except ContractError as exc:
        if "refusing to overwrite existing output" not in str(exc):
            raise
        (sprint_dir / "OUTPUTS" / name).unlink(missing_ok=True)
        return attach_output(room_path, artifact, kind=kind, name=name)


# --------------------------------------------------------------------------
# Per-decision handlers
# --------------------------------------------------------------------------


def _handle_halt_like(envelope: PlanningEnvelope, context: ExecutionContext) -> ExecutionRecord:
    input_ = envelope.input
    decision = envelope.decision
    candidate_commit = input_.candidate.commit if input_.candidate is not None else None
    requested_action = input_.requested_action if decision.reason == "reserved_action" else None
    item_id = _upsert_auth_item(
        context.room_path,
        room_id=input_.room_id,
        sprint_id=input_.active_sprint_id,
        candidate_commit=candidate_commit,
        reason=decision.reason,
        requested_reserved_action=requested_action,
        request=decision.halt_reason or decision.reason,
    )
    return ExecutionRecord(
        room_id=input_.room_id,
        decision=decision.decision,
        reason=decision.reason,
        mutated=True,
        auth_item_id=item_id,
        next_action="resolved by a human clearing the open auth-queue item",
    )


def _handle_skip_room(envelope: PlanningEnvelope) -> ExecutionRecord:
    return ExecutionRecord(
        room_id=envelope.input.room_id,
        decision=envelope.decision.decision,
        reason=envelope.decision.reason,
        mutated=False,
        next_action="an open auth-queue item already covers this room",
    )


def _handle_agent_route_placeholder(envelope: PlanningEnvelope) -> ExecutionRecord:
    """ROUTE_ARCHITECT / ROUTE_FRONTIER_CODER / ROUTE_CONTINUATION: recorded,
    not simulated. See module docstring."""
    decision = envelope.decision
    return ExecutionRecord(
        room_id=envelope.input.room_id,
        decision=decision.decision,
        reason=decision.reason,
        mutated=False,
        next_action=(
            f"requires {decision.target_agent} on the {decision.line} line; "
            "outside this sprint's scope, invoked externally and reported back "
            "through init-sprint/attach-output/validate"
        ),
    )


def _handle_route_judge(envelope: PlanningEnvelope, context: ExecutionContext) -> ExecutionRecord:
    input_ = envelope.input
    decision = envelope.decision
    if context.judge_adapter is None:
        return ExecutionRecord(
            room_id=input_.room_id,
            decision=decision.decision,
            reason=decision.reason,
            mutated=False,
            next_action="no judge adapter configured; pass --judge-adapter",
        )
    candidate = input_.candidate
    assert candidate is not None
    reject_if_doer(context.judge_adapter, candidate.doer_model_id)

    sprint_dir = context.room_path / "sprints" / input_.active_sprint_id
    mission = _safe_read_text(sprint_dir / "MISSION.md")
    constraints = _safe_read_text(sprint_dir / "CONSTRAINTS.md")
    request = JudgeRequest(
        room_id=input_.room_id,
        sprint_id=input_.active_sprint_id,
        candidate_commit=candidate.commit,
        doer_model_id=candidate.doer_model_id,
        declared_verifier_command=candidate.verifier.declared_command,
        verifier_outcome=candidate.verifier.outcome,
        evidence_ref=candidate.verifier.evidence_ref,
        evidence_digest=candidate.verifier.evidence_digest,
        mission=mission,
        constraints=constraints,
    )
    verdict = context.judge_adapter.judge(request)

    evidence_ref = candidate.verifier.evidence_ref or "OUTPUTS/verifier-report.json"
    document = {
        "schema_version": "frontier-run/judge-verdict-v1",
        "room_id": input_.room_id,
        "sprint_id": input_.active_sprint_id,
        "verdict": verdict.verdict,
        "judged_commit": candidate.commit,
        "judge_model_id": context.judge_adapter.model_id,
        "evidence_ref": {"path": evidence_ref, "digest": candidate.verifier.evidence_digest},
        "rationale": verdict.rationale,
    }
    temp_path = _write_temp_json(document)
    try:
        _attach_or_replace_orphan(
            context.room_path, sprint_dir, temp_path, kind="judge_verdict", name="judge-verdict.json"
        )
    finally:
        temp_path.unlink(missing_ok=True)

    _append_log(
        context.room_path,
        event="judge_verdict_attached",
        sprint_id=input_.active_sprint_id,
        candidate_commit=candidate.commit,
        verdict=verdict.verdict,
    )
    return ExecutionRecord(
        room_id=input_.room_id,
        decision=decision.decision,
        reason=decision.reason,
        mutated=True,
        next_action=f"judge returned {verdict.verdict}",
    )


def _safe_read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _handle_seal_result(envelope: PlanningEnvelope, context: ExecutionContext) -> ExecutionRecord:
    input_ = envelope.input
    decision = envelope.decision
    sprint_id = input_.active_sprint_id
    sprint_dir = context.room_path / "sprints" / sprint_id
    result_path = sprint_dir / "RESULT.json"
    result = _read_json(result_path)
    candidate = input_.candidate
    assert candidate is not None

    if result.get("status") not in {"DONE", "PARTIAL"}:
        result["status"] = "DONE"
    landing = result.setdefault("landing", {})
    if not landing.get("result_ref"):
        landing["result_ref"] = candidate.commit
    _write_json(result_path, result)

    # Resolved the same way assemble_room_input resolves its own room_path,
    # so the two independently-computed "ground truth" strings always agree
    # regardless of whether the caller already resolved context.room_path.
    close_command = f"python -m frontier_run validate {context.room_path.resolve(strict=False)} --close"
    report_relative_path = "OUTPUTS/close-validation-report.json"
    already_attached = any(
        isinstance(output, dict) and output.get("path") == report_relative_path
        for output in result.get("outputs", [])
    )
    if already_attached:
        # Idempotent replay (e.g. a crash between attaching evidence and
        # transitioning state): reuse the evidence already captured rather
        # than trying — and failing — to reattach an identically named
        # output, and rather than capturing a second, possibly different,
        # snapshot of validate --close for the same unchanged candidate.
        preliminary_outcome = _read_json(sprint_dir / report_relative_path).get("outcome", "failed")
    else:
        preliminary_errors = validate_room(context.room_path, close=True)
        preliminary_outcome = "passed" if not preliminary_errors else "failed"
        report_path = _write_temp_json(
            {"command": close_command, "outcome": preliminary_outcome, "errors": preliminary_errors}
        )
        try:
            _attach_or_replace_orphan(
                context.room_path,
                sprint_dir,
                report_path,
                kind="close-validation-report",
                name="close-validation-report.json",
            )
        finally:
            report_path.unlink(missing_ok=True)

    result = _read_json(result_path)
    verification = result.setdefault("verification", [])
    has_close_gate_record = any(
        isinstance(gate, dict) and gate.get("name") == "frontier-run close validation" for gate in verification
    )
    if not has_close_gate_record:
        verification.append(
            {
                "name": "frontier-run close validation",
                "command": close_command,
                "outcome": preliminary_outcome,
                "evidence": report_relative_path,
            }
        )
    result.setdefault("next_step", "human review and decision to accept this sealed result")
    result.setdefault(
        "reserved_to_human",
        ["merge", "deploy", "enable", "publish", "accept-policy"],
    )
    _write_json(result_path, result)

    if preliminary_outcome != "passed":
        item_id = _upsert_auth_item(
            context.room_path,
            room_id=input_.room_id,
            sprint_id=sprint_id,
            candidate_commit=candidate.commit,
            reason="close_gate_failed",
            request="the run-cohort close gate failed; see close-validation-report.json",
        )
        return ExecutionRecord(
            room_id=input_.room_id,
            decision=decision.decision,
            reason=decision.reason,
            mutated=True,
            closed=False,
            auth_item_id=item_id,
            next_action="close gate failed; preserved evidence and opened a candidate-bound auth item",
        )

    final_errors = validate_room(context.room_path, close=True)
    if final_errors:
        item_id = _upsert_auth_item(
            context.room_path,
            room_id=input_.room_id,
            sprint_id=sprint_id,
            candidate_commit=candidate.commit,
            reason="close_gate_failed",
            request="the run-cohort close gate failed on rerun; see close-validation-report.json",
        )
        return ExecutionRecord(
            room_id=input_.room_id,
            decision=decision.decision,
            reason=decision.reason,
            mutated=True,
            closed=False,
            auth_item_id=item_id,
            next_action="close gate failed on rerun after adding the close-validation record",
        )

    state_path = context.room_path / "state.json"
    state = _read_json(state_path)
    state["status"] = "CLOSED"
    state["updated_at"] = _now()
    # active_sprint is retained for sealed-result inspection; ADVANCE_EPIC
    # clears it on the next tick.
    _write_json(state_path, state)
    _append_log(context.room_path, event="sprint_sealed_by_cohort", sprint_id=sprint_id, result_ref=candidate.commit)
    return ExecutionRecord(
        room_id=input_.room_id, decision=decision.decision, reason=decision.reason, mutated=True, closed=True
    )


def _handle_advance_epic(envelope: PlanningEnvelope, context: ExecutionContext) -> ExecutionRecord:
    """Two separate files must change (room state.json and portfolio-run.json)
    and there is no cross-file transaction available. The write order below
    is deliberate: state.json is written FIRST, flipping the room to
    READY/active_sprint=null. A crash before the second write leaves the
    portfolio's project.sprint_id pointing at the just-closed sprint while
    the room is already READY — this is exactly the "READY-graph-tick"
    shape portfolio.py's validator already tolerates (active_sprint may be
    null while READY), so the crash window never trips the strict pre-flight
    validator or blocks the rest of the portfolio. run_cohort calls
    _reconcile_stale_portfolio_cursors before every validation pass, which
    completes the second write on the next invocation. The reverse order
    (portfolio first) has no such tolerated intermediate state: CLOSED
    requires an exact active_sprint/sprint_id match, so a crash there would
    make the mismatch permanent and unrecoverable without a human edit."""
    input_ = envelope.input
    decision = envelope.decision
    next_sprint_id = input_.epic_cursor.next_sprint_id
    if next_sprint_id is None:
        raise ExecutorError("ADVANCE_EPIC decision without a next_sprint_id in epic_cursor")

    state_path = context.room_path / "state.json"
    state = _read_json(state_path)
    if state.get("status") != "READY" or state.get("active_sprint") is not None:
        state["active_sprint"] = None
        state["status"] = "READY"
        state["updated_at"] = _now()
        state["next_step"] = f"Initialize sprint {next_sprint_id}"
        _write_json(state_path, state)
        _append_log(context.room_path, event="epic_advanced", next_sprint_id=next_sprint_id)

    _advance_portfolio_cursor(context.run_dir, input_.room_id, next_sprint_id)

    return ExecutionRecord(
        room_id=input_.room_id,
        decision=decision.decision,
        reason=decision.reason,
        mutated=True,
        next_action=f"next planned sprint is {next_sprint_id}",
    )


def _advance_portfolio_cursor(run_dir: Path, room_id: str, next_sprint_id: str) -> bool:
    """Idempotent: only writes portfolio-run.json if the cursor actually
    needs to move, so a replay (or the crash-recovery reconciliation pass)
    never produces a spurious write."""
    run_path = run_dir / "portfolio-run.json"
    document = _read_json(run_path)
    changed = False
    for project in document.get("projects", []):
        if project.get("room_id") == room_id and project.get("sprint_id") != next_sprint_id:
            project["sprint_id"] = next_sprint_id
            changed = True
            break
    if changed:
        _write_json(run_path, document)
    return changed


def _reconcile_stale_portfolio_cursors(run_dir: Path) -> list[str]:
    """Self-heals a crash between _handle_advance_epic's two writes: if a
    room already reflects the READY/no-active-sprint half of the advance but
    the portfolio's project.sprint_id still names the sprint that was just
    closed, complete the cursor write before the strict pre-flight validator
    runs. A no-op in the common (non-crashed) case. Returns the room_ids it
    repaired, for logging."""
    run_path = run_dir / "portfolio-run.json"
    try:
        document = _read_json(run_path)
    except ContractError:
        return []
    repaired: list[str] = []
    for project in document.get("projects", []):
        if not isinstance(project, dict) or not isinstance(project.get("sprints"), list):
            continue
        room_id = project.get("room_id")
        room_path_value = project.get("room_path")
        if not isinstance(room_id, str) or not isinstance(room_path_value, str):
            continue
        room_path = Path(room_path_value)
        try:
            state = _read_json(room_path / "state.json")
        except ContractError:
            continue
        if state.get("status") != "READY" or state.get("active_sprint") is not None:
            continue
        try:
            room_input = assemble_room_input(room_path, project)
        except (ContractError, OSError, KeyError):
            continue
        next_sprint_id = room_input.epic_cursor.next_sprint_id
        if next_sprint_id and _advance_portfolio_cursor(run_dir, room_id, next_sprint_id):
            repaired.append(room_id)
    return repaired


def _handle_complete_epic(envelope: PlanningEnvelope, context: ExecutionContext) -> ExecutionRecord:
    input_ = envelope.input
    decision = envelope.decision
    run_path = context.run_dir / "portfolio-run.json"
    document = _read_json(run_path)
    for project in document.get("projects", []):
        if project.get("room_id") == input_.room_id:
            project["status"] = "complete"
            break
    _write_json(run_path, document)
    _append_log(context.room_path, event="epic_completed", room_id=input_.room_id)
    return ExecutionRecord(
        room_id=input_.room_id,
        decision=decision.decision,
        reason=decision.reason,
        mutated=True,
        next_action="every dependency-graph node is sealed; acceptance remains human",
    )


# --------------------------------------------------------------------------
# Dispatch
# --------------------------------------------------------------------------


def execute(envelope: PlanningEnvelope, context: ExecutionContext) -> ExecutionRecord:
    decision = envelope.decision.decision
    if decision in {"HALT", "UNREACHABLE"}:
        return _handle_halt_like(envelope, context)
    if decision == "SKIP_ROOM":
        return _handle_skip_room(envelope)
    if decision in {"ROUTE_ARCHITECT", "ROUTE_FRONTIER_CODER", "ROUTE_CONTINUATION"}:
        return _handle_agent_route_placeholder(envelope)
    if decision == "ROUTE_JUDGE":
        return _handle_route_judge(envelope, context)
    if decision == "SEAL_RESULT":
        return _handle_seal_result(envelope, context)
    if decision == "ADVANCE_EPIC":
        return _handle_advance_epic(envelope, context)
    if decision == "COMPLETE_EPIC":
        return _handle_complete_epic(envelope, context)
    raise ExecutorError(f"no executor handler for decision {decision!r}")


# --------------------------------------------------------------------------
# The run-cohort loop: validate, then walk + execute until no progress
# --------------------------------------------------------------------------


def run_cohort(
    run_dir: Path,
    *,
    once: bool = False,
    judge_adapter: Optional[JudgeAdapter] = None,
    max_passes: int = 1000,
) -> tuple[list[str], list[ExecutionRecord]]:
    """Validates the portfolio and every room before any work — validation
    failure is a halt, never a skip-to-success, and nothing executes.
    Visits projects in ascending priority order, executing at most one
    decision per eligible room per pass. ``once=True`` performs exactly one
    pass (the deterministic test/integration surface). Otherwise, passes
    repeat until a pass makes no further mutation (every room is blocked or
    every project is complete) or ``max_passes`` is reached as a defensive
    backstop against a non-converging graph."""
    _reconcile_stale_portfolio_cursors(run_dir)
    portfolio_errors = validate_portfolio_run(run_dir)
    if portfolio_errors:
        return portfolio_errors, []

    records: list[ExecutionRecord] = []
    for _ in range(max_passes):
        document = _read_json(run_dir / "portfolio-run.json")
        projects_by_room = {
            project["room_id"]: project for project in document.get("projects", []) if isinstance(project, dict)
        }
        pass_records: list[ExecutionRecord] = []
        for envelope in walk_cohort(run_dir):
            project = projects_by_room.get(envelope.input.room_id)
            if project is None:
                continue
            context = ExecutionContext(
                room_path=Path(project["room_path"]),
                run_dir=run_dir,
                project=project,
                judge_adapter=judge_adapter,
            )
            pass_records.append(execute(envelope, context))
        records.extend(pass_records)
        if once:
            break
        if not pass_records or not any(record.mutated for record in pass_records):
            break
    return [], records
