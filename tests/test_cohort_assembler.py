"""End-to-end tests for assemble_room_input against real on-disk rooms:
malformed/ambiguous/tampered evidence, continuation reconciliation, CLOSED
sealed-evidence normalization, and crash/restart resumability."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from frontier_run.cohort import assemble_room_input, decide_room
from frontier_run.cohort_executor import ExecutionContext, execute
from frontier_run.contracts import _read_json, _write_json, attach_output, init_room, init_sprint
from frontier_run.judge import DeterministicFakeJudgeAdapter
from frontier_run.portfolio import add_room, init_portfolio_run


SHA_A = "a" * 40
SHA_B = "b" * 40
CANDIDATE_COMMIT = "1" * 40


class AssemblerTestBase(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.room = init_room(
            self.project,
            project_name="Example Project",
            repository="https://github.com/example/project",
            project_ref=SHA_A,
            canonical_path=str(self.project),
            governance_ref=SHA_B,
        )
        self.sprint_dir = init_sprint(
            self.room,
            sprint_id="build",
            objective="Build the thing",
            success_criterion="Tests pass",
            isolation_mode="git_worktree",
            work_path=str(self.root / "worktrees" / "build"),
            branch="frontier/build",
        )
        self.run_dir = self.root / "portfolio"
        init_portfolio_run(self.run_dir, run_id="window-1", governance_ref=SHA_B)
        add_room(self.run_dir, room=self.room, priority=1)

    def tearDown(self):
        self.tempdir.cleanup()

    def _project(self) -> dict:
        return _read_json(self.run_dir / "portfolio-run.json")["projects"][0]

    def _write(self, name: str, content) -> Path:
        path = self.root / name
        path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
        return path

    def _attach_verifier_report(self, name="verifier-report.json", content=None) -> str:
        content = content or {"command": "python -m unittest", "outcome": "passed"}
        report = self._write(name, content)
        attach_output(self.room, report, kind="verifier-report", name=name)
        digest_bytes = (self.sprint_dir / "OUTPUTS" / name).read_bytes()
        return "sha256:" + hashlib.sha256(digest_bytes).hexdigest()

    def _attach_candidate(self, commit=CANDIDATE_COMMIT, evidence_ref=None) -> None:
        digest = self._attach_verifier_report()
        if evidence_ref is None:
            evidence_ref = {"path": "OUTPUTS/verifier-report.json", "digest": digest}
        document = {
            "schema_version": "frontier-run/candidate-provenance-v1",
            "room_id": "example-project",
            "sprint_id": "build",
            "candidate_commit": commit,
            "doer_model_id": "frontier-coder-v1",
            "declared_verifier_command": "python -m unittest",
            "executed_verifier_command": "python -m unittest",
            "verifier_outcome": "passed",
            "evidence_ref": evidence_ref,
        }
        artifact = self._write("candidate-provenance.json", document)
        attach_output(self.room, artifact, kind="candidate-provenance")
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["landing"]["result_ref"] = commit
        result["verification"] = [
            {"name": "candidate verifier", "command": "python -m unittest", "outcome": "passed", "evidence": "OUTPUTS/verifier-report.json"}
        ]
        _write_json(result_path, result)

    def _inject_raw_output(self, name: str, document: dict, kind: str) -> None:
        """Bypasses attach_output's own gate to simulate corrupted or
        maliciously tampered on-disk state (e.g. hand-edited RESULT.json),
        which the assembler must still fail closed against."""
        path = self.sprint_dir / "OUTPUTS" / name
        path.write_text(json.dumps(document) + "\n", encoding="utf-8")
        digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result.setdefault("outputs", []).append(
            {
                "kind": kind,
                "path": f"OUTPUTS/{name}",
                "digest": digest,
                "media_type": "application/json",
                "schema_version": "frontier-run/judge-verdict-v1"
                if kind == "judge_verdict"
                else "frontier-run/candidate-provenance-v1",
            }
        )
        _write_json(result_path, result)


class TamperedAndMissingEvidenceTests(AssemblerTestBase):
    def test_tampered_candidate_evidence_yields_unavailable_gate_end_to_end(self):
        self._attach_candidate()
        # Tamper with the evidence bytes after attachment.
        (self.sprint_dir / "OUTPUTS" / "verifier-report.json").write_text('{"tampered": true}\n')
        room_input = assemble_room_input(self.room, self._project())
        self.assertIsNotNone(room_input.candidate)
        self.assertFalse(room_input.candidate.verifier.evidence_valid)
        decision = decide_room(room_input)
        self.assertEqual("HALT", decision.decision, "an unverifiable candidate must fail closed, never reach a judge")
        self.assertEqual("verifier_unavailable", decision.reason)

    def test_missing_evidence_file_yields_invalid_evidence(self):
        self._attach_candidate()
        (self.sprint_dir / "OUTPUTS" / "verifier-report.json").unlink()
        room_input = assemble_room_input(self.room, self._project())
        # attach_output's own re-validation on the next validate_room call
        # would already flag this; assemble_room_input must not crash and
        # must not treat missing evidence as valid.
        if room_input.candidate is not None:
            self.assertFalse(room_input.candidate.verifier.evidence_valid)


class MalformedAndAmbiguousVerdictTests(AssemblerTestBase):
    def _existing_verifier_digest(self) -> str:
        return "sha256:" + hashlib.sha256((self.sprint_dir / "OUTPUTS" / "verifier-report.json").read_bytes()).hexdigest()

    def test_two_matching_judge_verdicts_are_ambiguous_and_fail_closed(self):
        self._attach_candidate()
        verdict = {
            "schema_version": "frontier-run/judge-verdict-v1",
            "room_id": "example-project",
            "sprint_id": "build",
            "verdict": "allow",
            "judged_commit": CANDIDATE_COMMIT,
            "judge_model_id": "independent-judge-v1",
            "evidence_ref": {"path": "OUTPUTS/verifier-report.json", "digest": self._existing_verifier_digest()},
            "rationale": "First verdict.",
        }
        self._inject_raw_output("judge-verdict-1.json", verdict, "judge_verdict")
        self._inject_raw_output("judge-verdict-2.json", {**verdict, "rationale": "Second, conflicting verdict."}, "judge_verdict")

        room_input = assemble_room_input(self.room, self._project())
        self.assertIsNotNone(room_input.input_error)
        self.assertEqual("ambiguous_judge_verdict", room_input.input_error.kind)
        decision = decide_room(room_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("normalized_input_error", decision.reason)

    def test_malformed_verdict_enum_fails_closed(self):
        self._attach_candidate()
        verdict = {
            "schema_version": "frontier-run/judge-verdict-v1",
            "room_id": "example-project",
            "sprint_id": "build",
            "verdict": "approve",  # not a valid enum value
            "judged_commit": CANDIDATE_COMMIT,
            "judge_model_id": "independent-judge-v1",
            "evidence_ref": {"path": "OUTPUTS/verifier-report.json", "digest": self._existing_verifier_digest()},
            "rationale": "Malformed verdict.",
        }
        self._inject_raw_output("judge-verdict-bad.json", verdict, "judge_verdict")
        room_input = assemble_room_input(self.room, self._project())
        self.assertIsNotNone(room_input.input_error)
        decision = decide_room(room_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("normalized_input_error", decision.reason)


class ContinuationReconciliationTests(AssemblerTestBase):
    def test_matching_sprint_and_result_continuation_is_recognized(self):
        self._attach_candidate()
        sprint_path = self.sprint_dir / "sprint.json"
        sprint = _read_json(sprint_path)
        sprint["continuation"] = {"frozen_seam": "package.module:callable", "verifier_command": "python -m unittest"}
        _write_json(sprint_path, sprint)
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["continuation"] = {
            "required": True,
            "frozen_seam": "package.module:callable",
            "verifier_command": "python -m unittest",
        }
        _write_json(result_path, result)
        room_input = assemble_room_input(self.room, self._project())
        self.assertIsNotNone(room_input.continuation)
        self.assertEqual("package.module:callable", room_input.continuation.frozen_seam)

    def test_mismatched_seam_is_not_recognized_as_a_continuation_contract(self):
        self._attach_candidate()
        sprint_path = self.sprint_dir / "sprint.json"
        sprint = _read_json(sprint_path)
        sprint["continuation"] = {"frozen_seam": "package.module:callable", "verifier_command": "python -m unittest"}
        _write_json(sprint_path, sprint)
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["continuation"] = {
            "required": True,
            "frozen_seam": "other.module:callable",
            "verifier_command": "python -m unittest",
        }
        _write_json(result_path, result)
        room_input = assemble_room_input(self.room, self._project())
        self.assertIsNone(room_input.continuation)

    def test_required_false_is_not_recognized_as_a_continuation_contract(self):
        self._attach_candidate()
        sprint_path = self.sprint_dir / "sprint.json"
        sprint = _read_json(sprint_path)
        sprint["continuation"] = {"frozen_seam": "package.module:callable", "verifier_command": "python -m unittest"}
        _write_json(sprint_path, sprint)
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["continuation"] = {
            "required": False,
            "frozen_seam": "package.module:callable",
            "verifier_command": "python -m unittest",
        }
        _write_json(result_path, result)
        room_input = assemble_room_input(self.room, self._project())
        self.assertIsNone(room_input.continuation)

    def test_absent_continuation_is_valid_and_simply_prevents_continuation_routing(self):
        self._attach_candidate()
        room_input = assemble_room_input(self.room, self._project())
        self.assertIsNone(room_input.continuation)


class ClosedSealedEvidenceNormalizationTests(AssemblerTestBase):
    def test_closed_sealed_room_normalizes_to_no_candidate_no_verdict(self):
        self._attach_candidate()
        adapter = DeterministicFakeJudgeAdapter(model_id="independent-judge-v1", default_verdict="allow")
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["tokens"] = {"input": 10, "output": 5, "total": 15}
        _write_json(result_path, result)
        with (self.sprint_dir / "TOKENS.csv").open("a", encoding="utf-8") as handle:
            handle.write("build,frontier-coder-v1,10,5,notes\n")

        judge_input = assemble_room_input(self.room, self._project())
        judge_decision = decide_room(judge_input)
        self.assertEqual("ROUTE_JUDGE", judge_decision.decision)
        context = ExecutionContext(room_path=self.room, run_dir=self.run_dir, project=self._project(), judge_adapter=adapter)
        from frontier_run.cohort import PlanningEnvelope

        execute(PlanningEnvelope(input=judge_input, decision=judge_decision), context)
        seal_input = assemble_room_input(self.room, self._project())
        seal_decision = decide_room(seal_input)
        self.assertEqual("SEAL_RESULT", seal_decision.decision)
        record = execute(PlanningEnvelope(input=seal_input, decision=seal_decision), context)
        self.assertTrue(record.closed)

        # Candidate-provenance and judge_verdict files are still physically
        # present in OUTPUTS (historical evidence) — but a CLOSED room must
        # normalize to no current candidate and no current verdict.
        closed_input = assemble_room_input(self.room, self._project())
        self.assertEqual("CLOSED", closed_input.status)
        self.assertIsNone(closed_input.candidate)
        self.assertIsNone(closed_input.judge_verdict)
        closed_decision = decide_room(closed_input)
        self.assertIn(closed_decision.decision, {"ADVANCE_EPIC", "COMPLETE_EPIC", "HALT"})


class CrashRestartResumabilityTests(AssemblerTestBase):
    """Every step here re-derives state from disk via a fresh
    assemble_room_input call, as a new process would after a crash — proving
    each step's persistence is durable and self-sufficient."""

    def test_candidate_retention_survives_a_fresh_assembly_after_attach(self):
        self._attach_candidate()
        first = assemble_room_input(self.room, self._project())
        second = assemble_room_input(self.room, self._project())
        self.assertEqual(first.candidate, second.candidate)
        self.assertIsNotNone(second.candidate)

    def test_judge_attachment_survives_a_fresh_assembly_before_seal(self):
        self._attach_candidate()
        adapter = DeterministicFakeJudgeAdapter(model_id="independent-judge-v1", default_verdict="revise")
        envelope_input = assemble_room_input(self.room, self._project())
        decision = decide_room(envelope_input)
        self.assertEqual("ROUTE_JUDGE", decision.decision)
        from frontier_run.cohort import PlanningEnvelope

        context = ExecutionContext(room_path=self.room, run_dir=self.run_dir, project=self._project(), judge_adapter=adapter)
        execute(PlanningEnvelope(input=envelope_input, decision=decision), context)

        # Simulate a fresh process picking the room back up.
        resumed_input = assemble_room_input(self.room, self._project())
        self.assertIsNotNone(resumed_input.judge_verdict)
        self.assertEqual("revise", resumed_input.judge_verdict.verdict)
        resumed_decision = decide_room(resumed_input)
        self.assertEqual("ROUTE_FRONTIER_CODER", resumed_decision.decision, "revise without continuation falls back to premium")

    def test_graph_advance_survives_a_fresh_assembly(self):
        run_path = self.run_dir / "portfolio-run.json"
        document = _read_json(run_path)
        document["projects"][0]["sprints"] = [
            {"sprint_id": "build", "depends_on": []},
            {"sprint_id": "integration", "depends_on": ["build"]},
        ]
        _write_json(run_path, document)

        # Seal "build" directly (bypassing the full judge/seal dance — the
        # dependency-satisfaction contract only cares about a green close).
        close_command = f"python -m frontier_run validate {self.room.resolve()} --close"
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["status"] = "DONE"
        result["landing"]["result_ref"] = "3" * 40
        result["verification"] = [
            {
                "name": "frontier-run close validation",
                "command": close_command,
                "outcome": "passed",
                "evidence": "OUTPUTS/close-validation-report.json",
            }
        ]
        _write_json(result_path, result)
        report_path = self._write(
            "close-validation-report.json", {"command": close_command, "outcome": "passed", "errors": []}
        )
        attach_output(self.room, report_path, kind="close-validation-report", name="close-validation-report.json")
        state_path = self.room / "state.json"
        state = _read_json(state_path)
        state["status"] = "CLOSED"
        _write_json(state_path, state)

        from frontier_run.cohort import PlanningEnvelope

        room_input = assemble_room_input(self.room, self._project())
        decision = decide_room(room_input)
        self.assertEqual("ADVANCE_EPIC", decision.decision)
        context = ExecutionContext(room_path=self.room, run_dir=self.run_dir, project=self._project())
        execute(PlanningEnvelope(input=room_input, decision=decision), context)

        # Fresh process, fresh read: the portfolio and room must agree.
        resumed_project = self._project()
        self.assertEqual("integration", resumed_project["sprint_id"])
        resumed_state = _read_json(self.room / "state.json")
        self.assertIsNone(resumed_state["active_sprint"])
        self.assertEqual("READY", resumed_state["status"])


class AdversarialReviewRegressionTests(AssemblerTestBase):
    """Locks in fixes for the 7 findings confirmed by the sprint's required
    independent adversarial review."""

    def test_fabricated_close_report_content_is_rejected(self):
        # A report whose bytes are self-consistent (real digest) but whose
        # content was never produced by an actual `validate --close` run
        # (wrong/no command, no real invocation) must not satisfy a
        # dependency edge.
        run_path = self.run_dir / "portfolio-run.json"
        document = _read_json(run_path)
        document["projects"][0]["sprints"] = [
            {"sprint_id": "build", "depends_on": []},
            {"sprint_id": "integration", "depends_on": ["build"]},
        ]
        _write_json(run_path, document)
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["status"] = "DONE"
        result["landing"]["result_ref"] = "3" * 40
        result["verification"] = [
            {
                "name": "frontier-run close validation",
                "command": f"python -m frontier_run validate {self.room.resolve()} --close",
                "outcome": "passed",
                "evidence": "OUTPUTS/close-validation-report.json",
            }
        ]
        _write_json(result_path, result)
        # Fabricated: real digest, but the command was never actually run.
        report_path = self._write("close-validation-report.json", {"command": "echo totally-fake", "outcome": "passed"})
        attach_output(self.room, report_path, kind="close-validation-report", name="close-validation-report.json")
        state_path = self.room / "state.json"
        state = _read_json(state_path)
        state["status"] = "CLOSED"
        _write_json(state_path, state)

        room_input = assemble_room_input(self.room, self._project())
        self.assertEqual("deadlocked", room_input.epic_cursor.state, "a fabricated close report must not satisfy a dependency edge")

    def test_self_consistent_forged_command_is_still_rejected(self):
        # A forger who controls RESULT.json can set the gate's OWN recorded
        # "command" field to match a fabricated report's "command" field —
        # comparing the report only against the gate's self-reported command
        # would accept this. Both must independently match the real,
        # deterministically-derived expected command instead.
        run_path = self.run_dir / "portfolio-run.json"
        document = _read_json(run_path)
        document["projects"][0]["sprints"] = [
            {"sprint_id": "build", "depends_on": []},
            {"sprint_id": "integration", "depends_on": ["build"]},
        ]
        _write_json(run_path, document)
        fake_command = "echo totally-fake-but-self-consistent"
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["status"] = "DONE"
        result["landing"]["result_ref"] = "3" * 40
        result["verification"] = [
            {
                "name": "frontier-run close validation",
                "command": fake_command,
                "outcome": "passed",
                "evidence": "OUTPUTS/close-validation-report.json",
            }
        ]
        _write_json(result_path, result)
        report_path = self._write(
            "close-validation-report.json", {"command": fake_command, "outcome": "passed", "errors": []}
        )
        attach_output(self.room, report_path, kind="close-validation-report", name="close-validation-report.json")
        state_path = self.room / "state.json"
        state = _read_json(state_path)
        state["status"] = "CLOSED"
        _write_json(state_path, state)

        room_input = assemble_room_input(self.room, self._project())
        self.assertEqual(
            "deadlocked",
            room_input.epic_cursor.state,
            "a self-consistent but fabricated close report/gate pair must not satisfy a dependency edge",
        )

    def test_two_matching_candidate_provenance_documents_are_ambiguous_and_fail_closed(self):
        self._attach_verifier_report()
        digest = "sha256:" + hashlib.sha256((self.sprint_dir / "OUTPUTS" / "verifier-report.json").read_bytes()).hexdigest()
        document = {
            "schema_version": "frontier-run/candidate-provenance-v1",
            "room_id": "example-project",
            "sprint_id": "build",
            "candidate_commit": CANDIDATE_COMMIT,
            "doer_model_id": "frontier-coder-v1",
            "declared_verifier_command": "python -m unittest",
            "executed_verifier_command": "python -m unittest",
            "verifier_outcome": "passed",
            "evidence_ref": {"path": "OUTPUTS/verifier-report.json", "digest": digest},
        }
        first = self._write("candidate-provenance-1.json", document)
        attach_output(self.room, first, kind="candidate-provenance", name="candidate-provenance-1.json")
        # A second attach for the same commit is rejected outright by
        # attach_output's own duplicate-commit guard; simulate the
        # corrupted/hand-edited state that guard exists to defend against.
        self._inject_raw_output(
            "candidate-provenance-2.json", {**document, "doer_model_id": "a-different-doer"}, "candidate-provenance"
        )
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["landing"]["result_ref"] = CANDIDATE_COMMIT
        _write_json(result_path, result)

        room_input = assemble_room_input(self.room, self._project())
        self.assertIsNotNone(room_input.input_error)
        self.assertEqual("ambiguous_candidate_provenance", room_input.input_error.kind)
        decision = decide_room(room_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("normalized_input_error", decision.reason)

    def test_active_status_with_null_active_sprint_fails_closed(self):
        state_path = self.room / "state.json"
        state = _read_json(state_path)
        state["status"] = "ACTIVE"
        state["active_sprint"] = None
        _write_json(state_path, state)
        room_input = assemble_room_input(self.room, self._project())
        self.assertIsNotNone(room_input.input_error)
        self.assertEqual("active_sprint_required_for_status", room_input.input_error.kind)
        decision = decide_room(room_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("normalized_input_error", decision.reason)

    def test_closed_status_with_null_active_sprint_fails_closed(self):
        state_path = self.room / "state.json"
        state = _read_json(state_path)
        state["status"] = "CLOSED"
        state["active_sprint"] = None
        _write_json(state_path, state)
        room_input = assemble_room_input(self.room, self._project())
        self.assertIsNotNone(room_input.input_error)
        decision = decide_room(room_input)
        self.assertEqual("HALT", decision.decision)

    def test_ready_status_with_null_active_sprint_is_still_legitimate(self):
        state_path = self.room / "state.json"
        state = _read_json(state_path)
        state["status"] = "READY"
        state["active_sprint"] = None
        _write_json(state_path, state)
        room_input = assemble_room_input(self.room, self._project())
        self.assertIsNone(room_input.input_error)

    def test_reserved_action_survives_an_unreadable_auth_queue(self):
        (self.room / "auth-queue.json").write_text("{not valid json", encoding="utf-8")
        room_input = assemble_room_input(self.room, self._project(), requested_action="merge")
        self.assertIn("merge", room_input.reserved_actions, "room.json's reserved_actions must survive an unrelated unreadable file")
        decision = decide_room(room_input)
        self.assertEqual("HALT", decision.decision)
        self.assertEqual("reserved_action", decision.reason, "reserved-action dominance must hold even when another file is unreadable")


if __name__ == "__main__":
    unittest.main()
