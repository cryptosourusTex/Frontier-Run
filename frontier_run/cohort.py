"""Pure run-cohort decision core plus the impure assembler that feeds it.

Design authority: design/run-cohort/ARCHITECTURE.md and
design/run-cohort/decision-table.json at commit
44779406c46c9b6fa689b4f59d938b6c776d31af (branch
frontier/2026-07-run-cohort-arch), accepted for build 2026-07-13.

``decide_room`` is the pure, side-effect-free decision core: it performs no
file reads, git inspection, model calls, validation, or mutation. All impure
work (reading room/state/sprint/RESULT/auth-queue/portfolio files, hashing
evidence, walking the sprint dependency graph) lives in
``assemble_room_input`` and the helpers it calls.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, FrozenSet, Iterable, Optional, Tuple

from .contracts import ContractError, _read_json, _sha256


DATA_DIR = Path(__file__).resolve().parent / "data"
DECISION_TABLE_PATH = DATA_DIR / "decision-table.json"
SPRINT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")

# Loaded once at module import time so the pure decision core never performs
# a file read of its own; decision-table.json is the single enumerable
# source of truth for lifecycle routing (see ARCHITECTURE.md section 6).
with DECISION_TABLE_PATH.open(encoding="utf-8") as _handle:
    _DECISION_TABLE: dict[str, Any] = json.load(_handle)


# --------------------------------------------------------------------------
# Normalized input value objects
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class VerifierSnapshot:
    declared_command: str
    executed_command: str
    outcome: str  # "passed" | "failed" | "unavailable"
    evidence_ref: Optional[str]
    evidence_digest: Optional[str]
    evidence_valid: bool


@dataclass(frozen=True)
class CandidateSnapshot:
    commit: str
    doer_model_id: str
    verifier: VerifierSnapshot


@dataclass(frozen=True)
class JudgeVerdictSnapshot:
    room_id: str
    sprint_id: str
    verdict: str  # "allow" | "block" | "revise" | "escalate"
    judged_commit: str
    judge_model_id: str
    evidence_ref: Optional[str]
    rationale: str
    evidence_valid: bool


@dataclass(frozen=True)
class ContinuationContract:
    frozen_seam: str
    verifier_command: str


@dataclass(frozen=True)
class InputError:
    kind: str
    evidence_refs: Tuple[str, ...] = ()


@dataclass(frozen=True)
class EpicCursor:
    state: str  # "eligible" | "complete" | "deadlocked"
    next_sprint_id: Optional[str]


@dataclass(frozen=True)
class RoomDecisionInput:
    room_id: str
    status: str  # "READY" | "ACTIVE" | "CLOSED"
    active_sprint_id: Optional[str]
    reserved_actions: FrozenSet[str]
    requested_action: Optional[str]
    open_block_ids: Tuple[str, ...]
    input_error: Optional[InputError]
    epic_cursor: EpicCursor
    candidate: Optional[CandidateSnapshot]
    judge_verdict: Optional[JudgeVerdictSnapshot]
    continuation: Optional[ContinuationContract]
    # Internal-only refinement: a well-behaved assembler resolves more than
    # one room/sprint/candidate-matching judge_verdict artifact into
    # input_error (ARCHITECTURE.md section 4: "more than one sets
    # input_error and fails closed"), so this is never set true by
    # assemble_room_input. It exists so decide_room stays a total,
    # independently testable function over the full rule space declared in
    # decision-table.json's JUDGE_BINDING_FAILURE_RULE, matching the
    # ambiguous case exercised by table-driven tests.
    judge_binding_ambiguous: bool = False


# --------------------------------------------------------------------------
# Pure output value objects
# --------------------------------------------------------------------------

_ROUTE_DECISIONS = {
    "ROUTE_ARCHITECT",
    "ROUTE_FRONTIER_CODER",
    "ROUTE_JUDGE",
    "ROUTE_CONTINUATION",
}
_HALTING_DECISIONS = {"HALT", "UNREACHABLE"}
_ALL_DECISIONS = _ROUTE_DECISIONS | _HALTING_DECISIONS | {
    "SEAL_RESULT",
    "SKIP_ROOM",
    "ADVANCE_EPIC",
    "COMPLETE_EPIC",
}


@dataclass(frozen=True)
class Decision:
    room_id: str
    decision: str
    line: Optional[str]
    target_agent: Optional[str]
    reason: str
    halt_reason: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        base = {
            "room_id": self.room_id,
            "decision": self.decision,
            "line": self.line,
            "target_agent": self.target_agent,
            "reason": self.reason,
        }
        if self.decision in _HALTING_DECISIONS:
            base["halt_reason"] = self.halt_reason
        return base


@dataclass(frozen=True)
class PlanningEnvelope:
    """The exact Decision plus the same immutable input snapshot it was
    computed from. The executor consumes the selected dependency node from
    this snapshot and never recomputes routing or graph selection."""

    input: RoomDecisionInput
    decision: Decision


class DecisionTableError(AssertionError):
    """Raised when decision-table.json cannot resolve a case; a bug in the
    table or the core, never a normal outcome for well-formed input."""


# --------------------------------------------------------------------------
# Pure helper derivations
# --------------------------------------------------------------------------


def _derive_verifier_gate(verifier: VerifierSnapshot) -> str:
    """green | red | unavailable. Mirrors design/run-cohort/validate_design.py
    derive_verifier_gate: an exact-command mismatch or invalid evidence
    fails closed regardless of the literal declared outcome."""
    if verifier.declared_command != verifier.executed_command:
        return "unavailable"
    if verifier.outcome == "passed":
        return "green" if verifier.evidence_valid else "unavailable"
    if verifier.outcome == "failed":
        return "red" if verifier.evidence_valid else "unavailable"
    return "unavailable"


def _derive_continuation_ready(input: "RoomDecisionInput") -> bool:
    """A revision may use continuation only when the frozen seam and exact
    verifier command are present and identical across the sprint/result
    continuation contract (already reconciled by the assembler into
    ``input.continuation``) and the candidate's own declared/executed
    verifier commands (the third leg, compared here)."""
    continuation = input.continuation
    candidate = input.candidate
    if continuation is None or candidate is None:
        return False
    seam = continuation.frozen_seam
    command = continuation.verifier_command
    return bool(
        seam.strip()
        and command.strip()
        and candidate.verifier.declared_command == command
        and candidate.verifier.executed_command == command
    )


def _judge_binding_status(input: "RoomDecisionInput") -> str:
    """valid | invalid | ambiguous."""
    if input.judge_binding_ambiguous:
        return "ambiguous"
    verdict = input.judge_verdict
    candidate = input.candidate
    if verdict is None or candidate is None:
        return "invalid"
    valid = (
        verdict.room_id == input.room_id
        and verdict.sprint_id == input.active_sprint_id
        and verdict.judged_commit == candidate.commit
        and bool(verdict.judge_model_id.strip())
        and verdict.judge_model_id != candidate.doer_model_id
        and bool(verdict.rationale.strip())
        and verdict.evidence_valid
    )
    return "valid" if valid else "invalid"


# --------------------------------------------------------------------------
# Decision table plumbing
# --------------------------------------------------------------------------


def _find_row(status: str, candidate_present: bool, verdict: Optional[str]) -> dict[str, Any]:
    for row in _DECISION_TABLE["rows"]:
        if (
            row["status"] == status
            and row["candidate_present"] == candidate_present
            and row["verdict"] == verdict
        ):
            return row
    raise DecisionTableError(
        f"decision-table.json has no row for ({status}, {candidate_present}, {verdict})"
    )


def _match_case(cases: list[dict[str, Any]], context: dict[str, Any]) -> dict[str, Any]:
    matches = [
        case for case in cases if all(context.get(key) == value for key, value in case["when"].items())
    ]
    if len(matches) != 1:
        raise DecisionTableError(f"expected exactly one matching rule case, found {len(matches)} for {context}")
    return matches[0]


def _build_context(input: "RoomDecisionInput", row: dict[str, Any]) -> dict[str, Any]:
    rule = row["rule"]
    if rule in ("READY_RULE", "CLOSED_RULE"):
        return {"epic_cursor": input.epic_cursor.state}
    if rule == "JUDGE_RULE":
        assert input.candidate is not None
        gate = _derive_verifier_gate(input.candidate.verifier)
        return {"verifier_binding": "available" if gate in ("green", "red") else "unavailable"}
    if rule == "ALLOW_RULE":
        assert input.candidate is not None
        gate = _derive_verifier_gate(input.candidate.verifier)
        return {"verifier_gate": gate, "continuation_ready": _derive_continuation_ready(input)}
    if rule == "REVISION_RULE":
        return {"continuation_ready": _derive_continuation_ready(input)}
    return {}


def _build_decision(room_id: str, case: dict[str, Any]) -> Decision:
    decision = case["decision"]
    return Decision(
        room_id=room_id,
        decision=decision,
        line=case["line"],
        target_agent=case["target_agent"],
        reason=case["reason"],
        halt_reason=case.get("halt_reason") if decision in _HALTING_DECISIONS else None,
    )


# --------------------------------------------------------------------------
# The pure decision core
# --------------------------------------------------------------------------


def decide_room(input: RoomDecisionInput) -> Decision:
    """Deterministic, side-effect-free: same input always yields the same
    Decision. Implements the required precedence exactly:

    1. reserved action
    2. existing open auth block
    3. normalized input error
    4. lifecycle reachability
    5. judge binding
    6. green verifier evidence
    7. continuation eligibility
    8. epic cursor
    """
    table = _DECISION_TABLE

    # 1. reserved action
    if input.requested_action is not None and input.requested_action in input.reserved_actions:
        case = _match_case(table["rules"]["RESERVED_ACTION_RULE"], {"requested_action_is_reserved": True})
        return _build_decision(input.room_id, case)

    # 2. existing open auth block
    if input.open_block_ids:
        case = _match_case(table["rules"]["OPEN_BLOCK_RULE"], {"open_block": True})
        return _build_decision(input.room_id, case)

    # 3. normalized input error
    if input.input_error is not None:
        case = _match_case(table["rules"]["INPUT_ERROR_RULE"], {"input_error": True})
        return _build_decision(input.room_id, case)

    # 4. lifecycle reachability
    candidate_present = input.candidate is not None
    verdict_value = input.judge_verdict.verdict if input.judge_verdict is not None else None
    row = _find_row(input.status, candidate_present, verdict_value)

    if not row["reachable"]:
        case = _match_case(table["rules"][row["rule"]], {})
        return _build_decision(input.room_id, case)

    # 5. judge binding (only relevant once a verdict exists)
    if verdict_value is not None:
        binding = _judge_binding_status(input)
        if binding != "valid":
            case = _match_case(table["rules"]["JUDGE_BINDING_FAILURE_RULE"], {"judge_binding": binding})
            return _build_decision(input.room_id, case)

    # 6/7/8. green verifier evidence, continuation eligibility, epic cursor
    context = _build_context(input, row)
    case = _match_case(table["rules"][row["rule"]], context)
    return _build_decision(input.room_id, case)


# --------------------------------------------------------------------------
# Graph helpers (pure) — shared by portfolio semantic validation and epic
# cursor derivation. Mirrors design/run-cohort/validate_design.py exactly.
# --------------------------------------------------------------------------


def validate_sprint_graph(project: dict[str, Any]) -> list[str]:
    """Semantic checks JSON Schema cannot express for one project's optional
    ``sprints`` dependency graph. Returns an empty list when the project has
    no ``sprints`` key (legacy v1 projects are always valid here) or when the
    graph is well-formed."""
    nodes = project.get("sprints") if isinstance(project, dict) else None
    if nodes is None:
        return []
    errors: list[str] = []
    if not isinstance(nodes, list) or not nodes:
        return ["sprint dependency graph must be a non-empty array"]

    ids = [node.get("sprint_id") if isinstance(node, dict) else None for node in nodes]
    if len(ids) != len(set(ids)):
        errors.append("sprint dependency graph has duplicate sprint IDs")
    known = {node_id for node_id in ids if isinstance(node_id, str)}

    graph: dict[str, list[str]] = {}
    for node in nodes:
        if not isinstance(node, dict):
            errors.append("sprint dependency node must be an object")
            continue
        node_id = node.get("sprint_id")
        dependencies = node.get("depends_on")
        if not isinstance(dependencies, list):
            errors.append(f"sprint {node_id!r} depends_on must be an array")
            continue
        if len(dependencies) != len(set(dependencies)):
            errors.append(f"sprint {node_id!r} has duplicate dependency edges")
        graph[node_id] = dependencies
        if node_id in dependencies:
            errors.append(f"sprint {node_id!r} depends on itself")
        for dependency in dependencies:
            if dependency not in known:
                errors.append(f"sprint {node_id!r} depends on unknown sprint {dependency!r}")

    if project.get("sprint_id") not in known:
        errors.append("project sprint_id is not a member of its own dependency graph")

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in visiting:
            errors.append(f"sprint dependency graph has a cycle at {node_id!r}")
            return
        if node_id in visited:
            return
        visiting.add(node_id)
        for dependency in graph.get(node_id, []):
            if dependency in graph:
                visit(dependency)
        visiting.discard(node_id)
        visited.add(node_id)

    for node_id in graph:
        visit(node_id)

    return errors


def has_green_close_evidence(result: dict[str, Any]) -> bool:
    verification = result.get("verification")
    return bool(
        result.get("status") == "DONE"
        and isinstance(verification, list)
        and verification
        and all(isinstance(gate, dict) and gate.get("outcome") == "passed" for gate in verification)
        and any(
            gate.get("name") == "frontier-run close validation"
            and gate.get("outcome") == "passed"
            and gate.get("evidence_valid") is True
            for gate in verification
        )
    )


def derive_epic_cursor(
    nodes: list[dict[str, Any]], results: dict[str, dict[str, Any]]
) -> Tuple[str, Optional[str]]:
    """Pure: nodes is the project's sprint graph (or a synthesized one-node
    graph for a legacy project); results maps sprint_id to an already-loaded
    RESULT.json dict for every sprint that has run. Ties between
    simultaneously eligible nodes resolve by declared array order."""
    sealed = {
        sprint_id for sprint_id, result in results.items() if result.get("status") in {"DONE", "PARTIAL"}
    }
    completed = {sprint_id for sprint_id, result in results.items() if has_green_close_evidence(result)}
    node_ids = {node["sprint_id"] for node in nodes}
    if node_ids.issubset(completed):
        return ("complete", None)
    actionable = [node for node in nodes if node["sprint_id"] not in sealed]
    for node in actionable:
        if set(node["depends_on"]).issubset(completed):
            return ("eligible", node["sprint_id"])
    return ("deadlocked", None)


# --------------------------------------------------------------------------
# The impure assembler
# --------------------------------------------------------------------------


def _evidence_valid(sprint_dir: Path, evidence_ref: Any, digest: Any) -> bool:
    if not isinstance(evidence_ref, str) or not re.fullmatch(r"OUTPUTS/[A-Za-z0-9][A-Za-z0-9._-]*", evidence_ref):
        return False
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        return False
    candidate_path = sprint_dir / evidence_ref
    if candidate_path.is_symlink() or not candidate_path.is_file():
        return False
    root = sprint_dir.resolve()
    resolved = candidate_path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        return False
    return _sha256(resolved) == digest


def _close_report_content_valid(sprint_dir: Path, evidence_path: Any, expected_command: str) -> bool:
    """Path/digest integrity alone only proves the report bytes are what
    they claim to be, not that a real `validate --close` ever ran
    (ARCHITECTURE.md section 4: "The assembler checks that report's exact
    validate --close command and zero exit code"). ``expected_command`` must
    be independently derived from the room path (never read from
    RESULT.json's own gate record) — comparing the report only against the
    gate's self-reported command would let a forger set both attacker-
    controlled fields to the same fabricated value and pass. Requires the
    report to record the real expected command, a "passed" outcome, and an
    empty error list."""
    if not isinstance(evidence_path, str):
        return False
    try:
        report = _read_json(sprint_dir / evidence_path)
    except ContractError:
        return False
    if not isinstance(report, dict):
        return False
    if report.get("command") != expected_command:
        return False
    if report.get("outcome") != "passed":
        return False
    errors = report.get("errors", [])
    return isinstance(errors, list) and not errors


def _load_candidate_provenance(
    sprint_dir: Path, room_id: str, sprint_id: str, result: dict[str, Any]
) -> Tuple[Optional[CandidateSnapshot], Optional[InputError]]:
    """Mirrors _load_judge_verdict: ambiguous (more than one matching)
    candidate-provenance evidence must fail closed as input_error rather
    than silently normalizing to "no candidate" (ARCHITECTURE.md section 4:
    "input_error records ... ambiguous candidate/verdict evidence" —
    candidate is named explicitly, not just verdict)."""
    result_ref = result.get("landing", {}).get("result_ref")
    if not isinstance(result_ref, str) or not FULL_SHA.fullmatch(result_ref):
        return None, None
    outputs = result.get("outputs", [])
    provenance_docs = []
    for output in outputs if isinstance(outputs, list) else []:
        if not isinstance(output, dict) or output.get("kind") != "candidate-provenance":
            continue
        path = output.get("path")
        if not isinstance(path, str):
            continue
        artifact_path = sprint_dir / path
        if artifact_path.is_symlink() or not artifact_path.is_file():
            continue
        if _sha256(artifact_path) != output.get("digest"):
            continue
        try:
            provenance_docs.append((path, _read_json(artifact_path)))
        except ContractError:
            continue
    matching = [(path, doc) for path, doc in provenance_docs if doc.get("candidate_commit") == result_ref]
    if not matching:
        return None, None
    if len(matching) > 1:
        return None, InputError(
            kind="ambiguous_candidate_provenance", evidence_refs=tuple(sorted(path for path, _ in matching))
        )
    doc = matching[0][1]
    # Independently re-verify binding rather than trusting attach-time
    # gating alone (defense in depth, symmetric with _load_judge_verdict).
    if doc.get("room_id") != room_id or doc.get("sprint_id") != sprint_id:
        return None, InputError(kind="malformed_candidate_provenance")
    declared = doc.get("declared_verifier_command")
    executed = doc.get("executed_verifier_command")
    outcome = doc.get("verifier_outcome")
    evidence_ref_doc = doc.get("evidence_ref") or {}
    evidence_ref = evidence_ref_doc.get("path")
    evidence_digest = evidence_ref_doc.get("digest")
    doer_model_id = doc.get("doer_model_id")
    if (
        not isinstance(declared, str)
        or not isinstance(executed, str)
        or not isinstance(doer_model_id, str)
        or not doer_model_id.strip()
    ):
        return None, InputError(kind="malformed_candidate_provenance")
    if outcome not in {"passed", "failed", "unavailable"}:
        return None, InputError(kind="malformed_candidate_provenance")
    evidence_valid = (
        _evidence_valid(sprint_dir, evidence_ref, evidence_digest) if outcome in {"passed", "failed"} else False
    )
    return (
        CandidateSnapshot(
            commit=result_ref,
            doer_model_id=doer_model_id,
            verifier=VerifierSnapshot(
                declared_command=declared,
                executed_command=executed,
                outcome=outcome,
                evidence_ref=evidence_ref if isinstance(evidence_ref, str) else None,
                evidence_digest=evidence_digest if isinstance(evidence_digest, str) else None,
                evidence_valid=evidence_valid,
            ),
        ),
        None,
    )


def _load_judge_verdict(
    sprint_dir: Path, room_id: str, sprint_id: str, candidate: Optional[CandidateSnapshot], result: dict[str, Any]
) -> Tuple[Optional[JudgeVerdictSnapshot], Optional[InputError]]:
    if candidate is None:
        return None, None
    outputs = result.get("outputs", [])
    verdict_docs = []
    for output in outputs if isinstance(outputs, list) else []:
        if not isinstance(output, dict) or output.get("kind") != "judge_verdict":
            continue
        path = output.get("path")
        if not isinstance(path, str):
            continue
        artifact_path = sprint_dir / path
        if artifact_path.is_symlink() or not artifact_path.is_file():
            continue
        if _sha256(artifact_path) != output.get("digest"):
            continue
        try:
            verdict_docs.append(_read_json(artifact_path))
        except ContractError:
            continue
    matching = [
        doc
        for doc in verdict_docs
        if doc.get("room_id") == room_id
        and doc.get("sprint_id") == sprint_id
        and doc.get("judged_commit") == candidate.commit
    ]
    if not matching:
        return None, None
    if len(matching) > 1:
        return None, InputError(kind="ambiguous_judge_verdict", evidence_refs=tuple(sorted(
            output.get("path") for output in outputs
            if isinstance(output, dict) and output.get("kind") == "judge_verdict"
        )))
    doc = matching[0]
    verdict = doc.get("verdict")
    judge_model_id = doc.get("judge_model_id")
    rationale = doc.get("rationale")
    judged_commit = doc.get("judged_commit")
    evidence_ref_doc = doc.get("evidence_ref") or {}
    evidence_ref = evidence_ref_doc.get("path")
    evidence_digest = evidence_ref_doc.get("digest")
    if verdict not in {"allow", "block", "revise", "escalate"}:
        return None, InputError(kind="malformed_judge_verdict")
    if not isinstance(judge_model_id, str) or not isinstance(rationale, str) or not isinstance(judged_commit, str):
        return None, InputError(kind="malformed_judge_verdict")
    evidence_valid = _evidence_valid(sprint_dir, evidence_ref, evidence_digest)
    snapshot = JudgeVerdictSnapshot(
        room_id=doc.get("room_id"),
        sprint_id=doc.get("sprint_id"),
        verdict=verdict,
        judged_commit=judged_commit,
        judge_model_id=judge_model_id,
        evidence_ref=evidence_ref if isinstance(evidence_ref, str) else None,
        rationale=rationale,
        evidence_valid=evidence_valid,
    )
    return snapshot, None


def _load_continuation(sprint: dict[str, Any], result: dict[str, Any]) -> Optional[ContinuationContract]:
    sprint_continuation = sprint.get("continuation")
    result_continuation = result.get("continuation")
    if not isinstance(sprint_continuation, dict) or not isinstance(result_continuation, dict):
        return None
    seam = sprint_continuation.get("frozen_seam")
    command = sprint_continuation.get("verifier_command")
    if not isinstance(seam, str) or not seam.strip() or not isinstance(command, str) or not command.strip():
        return None
    if result_continuation.get("required") is not True:
        return None
    if result_continuation.get("frozen_seam") != seam or result_continuation.get("verifier_command") != command:
        return None
    return ContinuationContract(frozen_seam=seam, verifier_command=command)


def assemble_room_input(
    room_path: Path,
    project: dict[str, Any],
    *,
    requested_action: Optional[str] = None,
) -> RoomDecisionInput:
    """Impure, read-only. Reads room.json, state.json, auth-queue.json, the
    active sprint's sprint.json/RESULT.json, and every sprint's RESULT.json
    reachable from the project's dependency graph, then normalizes them into
    one immutable RoomDecisionInput. Never parses state.next_step, chooses
    the newest artifact by timestamp, or treats a dirty worktree as a
    retained candidate."""
    room_path = room_path.resolve(strict=False)
    room_id = project["room_id"]

    # room.json is read independently so a successfully-parsed
    # reserved_actions set survives even if state.json or auth-queue.json is
    # unreadable — reserved-action dominance must never be silently
    # weakened by an unrelated file failing to parse.
    try:
        room_data = _read_json(room_path / "room.json")
    except ContractError:
        return RoomDecisionInput(
            room_id=room_id,
            status="READY",
            active_sprint_id=None,
            reserved_actions=frozenset(),
            requested_action=requested_action,
            open_block_ids=(),
            input_error=InputError(kind="unreadable_room_files"),
            epic_cursor=EpicCursor(state="deadlocked", next_sprint_id=None),
            candidate=None,
            judge_verdict=None,
            continuation=None,
        )
    reserved_actions = frozenset(room_data.get("reserved_actions", []))

    try:
        state = _read_json(room_path / "state.json")
        queue = _read_json(room_path / "auth-queue.json")
    except ContractError:
        return RoomDecisionInput(
            room_id=room_id,
            status="READY",
            active_sprint_id=None,
            reserved_actions=reserved_actions,
            requested_action=requested_action,
            open_block_ids=(),
            input_error=InputError(kind="unreadable_room_files"),
            epic_cursor=EpicCursor(state="deadlocked", next_sprint_id=None),
            candidate=None,
            judge_verdict=None,
            continuation=None,
        )

    status = state.get("status")
    active_sprint_id = state.get("active_sprint")
    open_block_ids = tuple(
        item["id"]
        for item in queue.get("items", [])
        if isinstance(item, dict) and item.get("status") == "open" and isinstance(item.get("id"), str)
    )

    graph_nodes = project.get("sprints")
    if graph_nodes is None:
        graph_nodes = [{"sprint_id": project["sprint_id"], "depends_on": []}]

    results: dict[str, dict[str, Any]] = {}
    for node in graph_nodes:
        node_id = node.get("sprint_id") if isinstance(node, dict) else None
        if not isinstance(node_id, str):
            continue
        result_path = room_path / "sprints" / node_id / "RESULT.json"
        if result_path.is_file():
            try:
                loaded = _read_json(result_path)
            except ContractError:
                continue
            close_gate = next(
                (
                    gate
                    for gate in loaded.get("verification", [])
                    if isinstance(gate, dict) and gate.get("name") == "frontier-run close validation"
                ),
                None,
            )
            if close_gate is not None and close_gate.get("outcome") == "passed":
                evidence_path = close_gate.get("evidence")
                sprint_dir = room_path / "sprints" / node_id
                digest_valid = _evidence_valid(
                    sprint_dir,
                    evidence_path,
                    _output_digest(loaded, evidence_path),
                )
                # Ground truth, never read from the (attacker-controlled)
                # gate or report content: the gate's OWN recorded command
                # must also match, so a forger cannot make both attacker-
                # controlled fields agree with each other on a fabricated
                # value and pass.
                expected_command = f"python -m frontier_run validate {room_path} --close"
                close_gate["evidence_valid"] = (
                    digest_valid
                    and close_gate.get("command") == expected_command
                    and _close_report_content_valid(sprint_dir, evidence_path, expected_command)
                )
            results[node_id] = loaded

    epic_state, next_sprint_id = derive_epic_cursor(graph_nodes, results)
    epic_cursor = EpicCursor(state=epic_state, next_sprint_id=next_sprint_id)

    if status not in {"READY", "ACTIVE", "CLOSED"}:
        return RoomDecisionInput(
            room_id=room_id,
            status="READY",
            active_sprint_id=active_sprint_id,
            reserved_actions=reserved_actions,
            requested_action=requested_action,
            open_block_ids=open_block_ids,
            input_error=InputError(kind="malformed_state_status"),
            epic_cursor=epic_cursor,
            candidate=None,
            judge_verdict=None,
            continuation=None,
        )

    if active_sprint_id is None:
        # A null active_sprint is legitimate ONLY while READY (no sprint
        # framed yet, or the READY-graph-tick compatibility window from
        # ARCHITECTURE.md section 3). While ACTIVE or CLOSED, "the two
        # sprint IDs must still match" — a null active_sprint there is a
        # real state.json invariant violation and must fail closed rather
        # than being silently normalized into a routine no-candidate cell.
        return RoomDecisionInput(
            room_id=room_id,
            status=status,
            active_sprint_id=None,
            reserved_actions=reserved_actions,
            requested_action=requested_action,
            open_block_ids=open_block_ids,
            input_error=None if status == "READY" else InputError(kind="active_sprint_required_for_status"),
            epic_cursor=epic_cursor,
            candidate=None,
            judge_verdict=None,
            continuation=None,
        )

    sprint_dir = room_path / "sprints" / active_sprint_id
    try:
        sprint = _read_json(sprint_dir / "sprint.json")
        result = _read_json(sprint_dir / "RESULT.json")
    except ContractError:
        return RoomDecisionInput(
            room_id=room_id,
            status=status,
            active_sprint_id=active_sprint_id,
            reserved_actions=reserved_actions,
            requested_action=requested_action,
            open_block_ids=open_block_ids,
            input_error=InputError(kind="unreadable_sprint_files"),
            epic_cursor=epic_cursor,
            candidate=None,
            judge_verdict=None,
            continuation=None,
        )

    sealed = status == "CLOSED" and result.get("status") in {"DONE", "PARTIAL"}
    if sealed:
        candidate = None
        verdict = None
        input_error = None
    else:
        candidate, input_error = _load_candidate_provenance(sprint_dir, room_id, active_sprint_id, result)
        if input_error is None:
            verdict, input_error = _load_judge_verdict(sprint_dir, room_id, active_sprint_id, candidate, result)
        else:
            verdict = None

    continuation = _load_continuation(sprint, result)

    return RoomDecisionInput(
        room_id=room_id,
        status=status,
        active_sprint_id=active_sprint_id,
        reserved_actions=reserved_actions,
        requested_action=requested_action,
        open_block_ids=open_block_ids,
        input_error=input_error,
        epic_cursor=epic_cursor,
        candidate=candidate,
        judge_verdict=verdict,
        continuation=continuation,
    )


def _output_digest(result: dict[str, Any], path: Any) -> Optional[str]:
    for output in result.get("outputs", []):
        if isinstance(output, dict) and output.get("path") == path:
            digest = output.get("digest")
            return digest if isinstance(digest, str) else None
    return None


# --------------------------------------------------------------------------
# Cohort walker
# --------------------------------------------------------------------------


def walk_cohort(run_dir: Path, *, requested_action: Optional[str] = None) -> Iterable[PlanningEnvelope]:
    """Impure: one pass over every project in a portfolio run, ascending
    priority order, yielding one PlanningEnvelope per project. Does not loop
    and does not execute anything — the caller (the CLI's run-cohort loop)
    decides how many passes to make and calls cohort_executor.execute on
    each envelope."""
    document = _read_json(run_dir / "portfolio-run.json")
    projects = sorted(
        (project for project in document.get("projects", []) if isinstance(project, dict)),
        key=lambda project: project.get("priority", 0),
    )
    for project in projects:
        if project.get("status") == "complete":
            continue
        room_path = Path(project["room_path"])
        room_input = assemble_room_input(room_path, project, requested_action=requested_action)
        decision = decide_room(room_input)
        yield PlanningEnvelope(input=room_input, decision=decision)
