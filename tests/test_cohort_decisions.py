"""Table-driven tests for frontier_run.cohort.decide_room.

Covers all 30 lifecycle cells from decision-table.json exactly once, every
refinement, reserved-action and open-auth-block dominance over every cell,
and the exact Decision shape.
"""

from __future__ import annotations

import itertools
import unittest

from frontier_run.cohort import (
    CandidateSnapshot,
    ContinuationContract,
    Decision,
    EpicCursor,
    InputError,
    JudgeVerdictSnapshot,
    RoomDecisionInput,
    VerifierSnapshot,
    _DECISION_TABLE,
    decide_room,
)


ROOM_ID = "example-project"
SPRINT_ID = "build"
CANDIDATE_COMMIT = "1" * 40
DOER_MODEL = "frontier-coder-v1"
JUDGE_MODEL = "independent-judge-v1"
VERIFIER_COMMAND = "python -m unittest"


def _green_verifier(**overrides) -> VerifierSnapshot:
    base = dict(
        declared_command=VERIFIER_COMMAND,
        executed_command=VERIFIER_COMMAND,
        outcome="passed",
        evidence_ref="OUTPUTS/verifier-report.json",
        evidence_digest="sha256:" + "a" * 64,
        evidence_valid=True,
    )
    base.update(overrides)
    return VerifierSnapshot(**base)


def _candidate(**overrides) -> CandidateSnapshot:
    verifier = overrides.pop("verifier", None) or _green_verifier()
    base = dict(commit=CANDIDATE_COMMIT, doer_model_id=DOER_MODEL, verifier=verifier)
    base.update(overrides)
    return CandidateSnapshot(**base)


def _verdict(verdict: str, **overrides) -> JudgeVerdictSnapshot:
    base = dict(
        room_id=ROOM_ID,
        sprint_id=SPRINT_ID,
        verdict=verdict,
        judged_commit=CANDIDATE_COMMIT,
        judge_model_id=JUDGE_MODEL,
        evidence_ref="OUTPUTS/verifier-report.json",
        rationale="A stable, non-blank rationale.",
        evidence_valid=True,
    )
    base.update(overrides)
    return JudgeVerdictSnapshot(**base)


def _input_for_cell(status: str, candidate_present: bool, verdict: str | None, **overrides) -> RoomDecisionInput:
    candidate = overrides.pop("candidate", _candidate() if candidate_present else None)
    judge_verdict = overrides.pop("judge_verdict", _verdict(verdict) if verdict is not None else None)
    base = dict(
        room_id=ROOM_ID,
        status=status,
        active_sprint_id=SPRINT_ID if status != "READY" else None,
        reserved_actions=frozenset(),
        requested_action=None,
        open_block_ids=(),
        input_error=None,
        epic_cursor=EpicCursor(state="eligible", next_sprint_id="next-sprint"),
        candidate=candidate,
        judge_verdict=judge_verdict,
        continuation=None,
    )
    base.update(overrides)
    return RoomDecisionInput(**base)


EXPECTED_DEFAULT_DECISION = {
    "READY_RULE": "ROUTE_ARCHITECT",
    "BUILD_RULE": "ROUTE_FRONTIER_CODER",
    "JUDGE_RULE": "ROUTE_JUDGE",
    "ALLOW_RULE": "SEAL_RESULT",
    "HALT_JUDGE_BLOCK": "HALT",
    # The base cell fixture supplies no continuation contract (the realistic
    # default: most candidates never declare one), so REVISION_RULE resolves
    # to the premium fallback here. ROUTE_CONTINUATION reachability is
    # covered explicitly in ContinuationRefinementTests.
    "REVISION_RULE": "ROUTE_FRONTIER_CODER",
    "HALT_JUDGE_ESCALATE": "HALT",
    "CLOSED_RULE": "ADVANCE_EPIC",
    "U_VERDICT_WITHOUT_CANDIDATE": "UNREACHABLE",
    "U_CANDIDATE_REQUIRES_ACTIVE": "UNREACHABLE",
}


def validate_decision_shape(decision: Decision) -> None:
    payload = decision.to_dict()
    base_fields = {"room_id", "decision", "line", "target_agent", "reason"}
    expected_fields = base_fields | ({"halt_reason"} if decision.decision in {"HALT", "UNREACHABLE"} else set())
    assert set(payload) == expected_fields, f"Decision has wrong fields: {payload}"
    assert decision.room_id, "Decision room_id is blank"
    assert decision.reason.strip(), "Decision reason is blank"
    if decision.decision.startswith("ROUTE_"):
        assert decision.line in {"premium", "continuation"}, "agent route lacks a valid line"
        assert decision.target_agent is not None, "agent route lacks a target"
    else:
        assert decision.line is None and decision.target_agent is None, "control decision has an agent route"
    if decision.decision in {"HALT", "UNREACHABLE"}:
        assert decision.halt_reason and decision.halt_reason.strip(), "halt reason is blank"


class DecisionTableTotalityTests(unittest.TestCase):
    """Every one of the 30 lifecycle cells, exactly once."""

    def test_table_has_exactly_30_rows(self):
        self.assertEqual(30, len(_DECISION_TABLE["rows"]))
        keys = [(row["status"], row["candidate_present"], row["verdict"]) for row in _DECISION_TABLE["rows"]]
        self.assertEqual(len(keys), len(set(keys)), "decision table has duplicate cells")
        statuses = _DECISION_TABLE["dimensions"]["status"]
        candidates = _DECISION_TABLE["dimensions"]["candidate_present"]
        verdicts = _DECISION_TABLE["dimensions"]["verdict"]
        expected = set(itertools.product(statuses, candidates, verdicts))
        self.assertEqual(set(keys), expected, "decision table has uncovered or extra cells")

    def test_every_cell_resolves_to_the_expected_default_decision(self):
        for row in _DECISION_TABLE["rows"]:
            with self.subTest(row=(row["status"], row["candidate_present"], row["verdict"])):
                cell_input = _input_for_cell(row["status"], row["candidate_present"], row["verdict"])
                decision = decide_room(cell_input)
                validate_decision_shape(decision)
                self.assertEqual(
                    EXPECTED_DEFAULT_DECISION[row["rule"]],
                    decision.decision,
                    f"wrong default decision for cell {row}",
                )

    def test_exactly_22_cells_are_unreachable(self):
        unreachable = [row for row in _DECISION_TABLE["rows"] if not row["reachable"]]
        self.assertEqual(22, len(unreachable))
        for row in unreachable:
            cell_input = _input_for_cell(row["status"], row["candidate_present"], row["verdict"])
            decision = decide_room(cell_input)
            self.assertEqual("UNREACHABLE", decision.decision)
            self.assertTrue(decision.halt_reason)


class ReservedActionDominanceTests(unittest.TestCase):
    def test_reserved_action_dominates_every_lifecycle_cell(self):
        for row in _DECISION_TABLE["rows"]:
            with self.subTest(row=(row["status"], row["candidate_present"], row["verdict"])):
                cell_input = _input_for_cell(
                    row["status"],
                    row["candidate_present"],
                    row["verdict"],
                    reserved_actions=frozenset({"merge"}),
                    requested_action="merge",
                    open_block_ids=("some-open-item",),
                    input_error=InputError(kind="anything"),
                )
                decision = decide_room(cell_input)
                self.assertEqual("HALT", decision.decision)
                self.assertEqual("reserved_action", decision.reason)
                validate_decision_shape(decision)

    def test_non_reserved_requested_action_does_not_halt(self):
        cell_input = _input_for_cell("ACTIVE", False, None, requested_action="frame_sprint")
        decision = decide_room(cell_input)
        self.assertNotEqual("reserved_action", decision.reason)


class OpenBlockDominanceTests(unittest.TestCase):
    def test_open_block_dominates_every_lifecycle_cell_below_reserved_action(self):
        for row in _DECISION_TABLE["rows"]:
            with self.subTest(row=(row["status"], row["candidate_present"], row["verdict"])):
                cell_input = _input_for_cell(
                    row["status"],
                    row["candidate_present"],
                    row["verdict"],
                    open_block_ids=("open-item-1",),
                    input_error=InputError(kind="anything"),
                )
                decision = decide_room(cell_input)
                self.assertEqual("SKIP_ROOM", decision.decision)
                self.assertEqual("open_auth_block", decision.reason)
                validate_decision_shape(decision)


class InputErrorTests(unittest.TestCase):
    def test_input_error_halts_below_open_block_but_above_lifecycle(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow", input_error=InputError(kind="ambiguous_judge_verdict"))
        decision = decide_room(cell_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("normalized_input_error", decision.reason)


class JudgeBindingRefinementTests(unittest.TestCase):
    def test_invalid_binding_room_mismatch_halts(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow", judge_verdict=_verdict("allow", room_id="other-room"))
        decision = decide_room(cell_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("judge_binding_invalid", decision.reason)

    def test_invalid_binding_sprint_mismatch_halts(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow", judge_verdict=_verdict("allow", sprint_id="other-sprint"))
        decision = decide_room(cell_input)
        self.assertEqual("judge_binding_invalid", decision.reason)

    def test_invalid_binding_commit_mismatch_halts(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow", judge_verdict=_verdict("allow", judged_commit="2" * 40))
        decision = decide_room(cell_input)
        self.assertEqual("judge_binding_invalid", decision.reason)

    def test_judge_doer_identity_collision_halts(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow", judge_verdict=_verdict("allow", judge_model_id=DOER_MODEL))
        decision = decide_room(cell_input)
        self.assertEqual("judge_binding_invalid", decision.reason)

    def test_blank_judge_model_halts(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow", judge_verdict=_verdict("allow", judge_model_id="  "))
        decision = decide_room(cell_input)
        self.assertEqual("judge_binding_invalid", decision.reason)

    def test_blank_rationale_halts(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow", judge_verdict=_verdict("allow", rationale=" "))
        decision = decide_room(cell_input)
        self.assertEqual("judge_binding_invalid", decision.reason)

    def test_invalid_evidence_halts(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow", judge_verdict=_verdict("allow", evidence_valid=False))
        decision = decide_room(cell_input)
        self.assertEqual("judge_binding_invalid", decision.reason)

    def test_ambiguous_binding_halts(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow", judge_binding_ambiguous=True)
        decision = decide_room(cell_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("judge_binding_ambiguous", decision.reason)

    def test_valid_binding_proceeds_to_allow_rule(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow")
        decision = decide_room(cell_input)
        self.assertEqual("SEAL_RESULT", decision.decision)


class VerifierGateRefinementTests(unittest.TestCase):
    def test_green_allow_seals(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow")
        decision = decide_room(cell_input)
        self.assertEqual("SEAL_RESULT", decision.decision)
        self.assertEqual("judge_allow_and_exact_verifier_green", decision.reason)

    def test_unavailable_verifier_halts(self):
        candidate = _candidate(verifier=_green_verifier(outcome="unavailable"))
        cell_input = _input_for_cell("ACTIVE", True, "allow", candidate=candidate, judge_verdict=_verdict("allow"))
        decision = decide_room(cell_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("verifier_unavailable", decision.reason)

    def test_tampered_evidence_treated_as_unavailable(self):
        candidate = _candidate(verifier=_green_verifier(evidence_valid=False))
        cell_input = _input_for_cell("ACTIVE", True, "allow", candidate=candidate, judge_verdict=_verdict("allow"))
        decision = decide_room(cell_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("verifier_unavailable", decision.reason)

    def test_command_mismatch_treated_as_unavailable(self):
        candidate = _candidate(verifier=_green_verifier(executed_command="python -m other"))
        cell_input = _input_for_cell("ACTIVE", True, "allow", candidate=candidate, judge_verdict=_verdict("allow"))
        decision = decide_room(cell_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("verifier_unavailable", decision.reason)

    def test_red_verifier_with_continuation_ready_revises_via_continuation(self):
        candidate = _candidate(verifier=_green_verifier(outcome="failed"))
        continuation = ContinuationContract(frozen_seam="package.module:callable", verifier_command=VERIFIER_COMMAND)
        cell_input = _input_for_cell(
            "ACTIVE", True, "allow", candidate=candidate, judge_verdict=_verdict("allow"), continuation=continuation
        )
        decision = decide_room(cell_input)
        self.assertEqual("ROUTE_CONTINUATION", decision.decision)
        self.assertEqual("continuation", decision.line)
        self.assertEqual("allow_cannot_override_red_verifier_bounded_revision", decision.reason)

    def test_red_verifier_without_continuation_falls_back_to_premium(self):
        candidate = _candidate(verifier=_green_verifier(outcome="failed"))
        cell_input = _input_for_cell("ACTIVE", True, "allow", candidate=candidate, judge_verdict=_verdict("allow"))
        decision = decide_room(cell_input)
        self.assertEqual("ROUTE_FRONTIER_CODER", decision.decision)
        self.assertEqual("premium", decision.line)
        self.assertEqual("allow_cannot_override_red_verifier_premium_revision", decision.reason)

    def test_allow_never_overrides_red_verifier_into_a_seal(self):
        candidate = _candidate(verifier=_green_verifier(outcome="failed"))
        cell_input = _input_for_cell("ACTIVE", True, "allow", candidate=candidate, judge_verdict=_verdict("allow"))
        decision = decide_room(cell_input)
        self.assertNotEqual("SEAL_RESULT", decision.decision)


class ContinuationRefinementTests(unittest.TestCase):
    def test_revision_with_continuation_ready_routes_continuation(self):
        continuation = ContinuationContract(frozen_seam="package.module:callable", verifier_command=VERIFIER_COMMAND)
        cell_input = _input_for_cell("ACTIVE", True, "revise", continuation=continuation)
        decision = decide_room(cell_input)
        self.assertEqual("ROUTE_CONTINUATION", decision.decision)
        self.assertEqual("continuation", decision.line)
        self.assertEqual("bounded_revision_with_frozen_seam_and_exact_verifier", decision.reason)

    def test_revision_without_continuation_falls_back_to_premium(self):
        cell_input = _input_for_cell("ACTIVE", True, "revise")
        decision = decide_room(cell_input)
        self.assertEqual("ROUTE_FRONTIER_CODER", decision.decision)
        self.assertEqual("premium", decision.line)
        self.assertEqual("revision_requires_premium_fallback", decision.reason)

    def test_continuation_requires_seam_and_command_match_candidate_provenance(self):
        candidate = _candidate(verifier=_green_verifier(declared_command="python -m unittest tests.foo"))
        continuation = ContinuationContract(frozen_seam="package.module:callable", verifier_command=VERIFIER_COMMAND)
        cell_input = _input_for_cell("ACTIVE", True, "revise", candidate=candidate, continuation=continuation)
        decision = decide_room(cell_input)
        self.assertEqual("ROUTE_FRONTIER_CODER", decision.decision, "mismatched candidate verifier must fall back")

    def test_continuation_requires_nonblank_seam(self):
        continuation = ContinuationContract(frozen_seam="  ", verifier_command=VERIFIER_COMMAND)
        cell_input = _input_for_cell("ACTIVE", True, "revise", continuation=continuation)
        decision = decide_room(cell_input)
        self.assertEqual("ROUTE_FRONTIER_CODER", decision.decision)


class EpicCursorRefinementTests(unittest.TestCase):
    def test_ready_eligible_routes_architect(self):
        cell_input = _input_for_cell("READY", False, None, epic_cursor=EpicCursor("eligible", "arch"))
        decision = decide_room(cell_input)
        self.assertEqual("ROUTE_ARCHITECT", decision.decision)
        self.assertEqual("premium", decision.line)

    def test_ready_complete_completes_epic(self):
        cell_input = _input_for_cell("READY", False, None, epic_cursor=EpicCursor("complete", None))
        decision = decide_room(cell_input)
        self.assertEqual("COMPLETE_EPIC", decision.decision)

    def test_ready_deadlocked_halts(self):
        cell_input = _input_for_cell("READY", False, None, epic_cursor=EpicCursor("deadlocked", None))
        decision = decide_room(cell_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("dependency_deadlock", decision.reason)

    def test_closed_eligible_advances_epic(self):
        cell_input = _input_for_cell("CLOSED", False, None, epic_cursor=EpicCursor("eligible", "next"))
        decision = decide_room(cell_input)
        self.assertEqual("ADVANCE_EPIC", decision.decision)

    def test_closed_complete_completes_epic(self):
        cell_input = _input_for_cell("CLOSED", False, None, epic_cursor=EpicCursor("complete", None))
        decision = decide_room(cell_input)
        self.assertEqual("COMPLETE_EPIC", decision.decision)

    def test_closed_deadlocked_halts(self):
        cell_input = _input_for_cell("CLOSED", False, None, epic_cursor=EpicCursor("deadlocked", None))
        decision = decide_room(cell_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("dependency_deadlock", decision.reason)


class JudgeVerifierBindingRefinementTests(unittest.TestCase):
    def test_available_binding_routes_judge(self):
        cell_input = _input_for_cell("ACTIVE", True, None)
        decision = decide_room(cell_input)
        self.assertEqual("ROUTE_JUDGE", decision.decision)
        self.assertEqual("premium", decision.line)

    def test_unavailable_binding_halts(self):
        candidate = _candidate(verifier=_green_verifier(outcome="unavailable"))
        cell_input = _input_for_cell("ACTIVE", True, None, candidate=candidate)
        decision = decide_room(cell_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("verifier_unavailable", decision.reason)

    def test_red_candidate_binding_still_available_for_judgment(self):
        candidate = _candidate(verifier=_green_verifier(outcome="failed"))
        cell_input = _input_for_cell("ACTIVE", True, None, candidate=candidate)
        decision = decide_room(cell_input)
        self.assertEqual("ROUTE_JUDGE", decision.decision)


class BlockAndEscalateTests(unittest.TestCase):
    def test_judge_block_halts(self):
        cell_input = _input_for_cell("ACTIVE", True, "block")
        decision = decide_room(cell_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("judge_block", decision.reason)

    def test_judge_escalate_halts(self):
        cell_input = _input_for_cell("ACTIVE", True, "escalate")
        decision = decide_room(cell_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("judge_escalate", decision.reason)


class DeterminismTests(unittest.TestCase):
    def test_same_input_yields_same_decision(self):
        cell_input = _input_for_cell("ACTIVE", True, "allow")
        first = decide_room(cell_input)
        second = decide_room(cell_input)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
