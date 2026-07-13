"""Tests for the thin run-cohort executor."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from frontier_run.cohort import PlanningEnvelope, assemble_room_input, decide_room, walk_cohort
from frontier_run.cohort_executor import ExecutionContext, execute
from frontier_run.contracts import _read_json, _write_json, attach_output, init_room, init_sprint, validate_room
from frontier_run.judge import DeterministicFakeJudgeAdapter, JudgeVerdict
from frontier_run.portfolio import add_room, init_portfolio_run, validate_portfolio_run


SHA_A = "a" * 40
SHA_B = "b" * 40
CANDIDATE_COMMIT = "1" * 40


class CohortExecutorTestBase(unittest.TestCase):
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

    def _write(self, name: str, content) -> Path:
        path = self.root / name
        path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
        return path

    def _attach_verifier_report(self) -> None:
        report = self._write("verifier-report.json", {"command": "python -m unittest", "outcome": "passed"})
        attach_output(self.room, report, kind="verifier-report", name="verifier-report.json")

    def _evidence_ref(self) -> dict:
        digest_path = self.sprint_dir / "OUTPUTS" / "verifier-report.json"
        digest = "sha256:" + hashlib.sha256(digest_path.read_bytes()).hexdigest()
        return {"path": "OUTPUTS/verifier-report.json", "digest": digest}

    def _attach_candidate(self, **overrides) -> dict:
        self._attach_verifier_report()
        document = {
            "schema_version": "frontier-run/candidate-provenance-v1",
            "room_id": "example-project",
            "sprint_id": "build",
            "candidate_commit": CANDIDATE_COMMIT,
            "doer_model_id": "frontier-coder-v1",
            "declared_verifier_command": "python -m unittest",
            "executed_verifier_command": "python -m unittest",
            "verifier_outcome": "passed",
            "evidence_ref": self._evidence_ref(),
        }
        document.update(overrides)
        artifact = self._write("candidate-provenance.json", document)
        output = attach_output(self.room, artifact, kind="candidate-provenance")
        # In production the frontier-coder that produced this candidate is
        # the one that records its own landing commit, same as every
        # existing single-sprint workflow (see test_contracts.py). Simulate
        # that here so assemble_room_input recognizes a retained candidate.
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["landing"]["result_ref"] = document["candidate_commit"]
        # Simulated: the frontier-coder that produced this candidate already
        # ran and recorded its own real verification (same as every existing
        # single-sprint workflow), independent of the cohort executor's own
        # later self-referential "frontier-run close validation" record.
        result["verification"] = [
            {
                "name": "candidate verifier",
                "command": "python -m unittest",
                "outcome": "passed",
                "evidence": "OUTPUTS/verifier-report.json",
            }
        ]
        _write_json(result_path, result)
        return output

    def _populate_tokens(self, tokens_in: int = 100, tokens_out: int = 50) -> None:
        # Simulated: the frontier-coder that produced the candidate also
        # records its own token spend, same as every existing single-sprint
        # workflow (contracts.py's close-out validator requires it).
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["tokens"] = {"input": tokens_in, "output": tokens_out, "total": tokens_in + tokens_out}
        _write_json(result_path, result)
        with (self.sprint_dir / "TOKENS.csv").open("a", encoding="utf-8") as handle:
            handle.write(f"build,frontier-coder-v1,{tokens_in},{tokens_out},candidate build\n")

    def _project_entry(self) -> dict:
        document = _read_json(self.run_dir / "portfolio-run.json")
        return document["projects"][0]

    def _context(self, judge_adapter=None) -> ExecutionContext:
        return ExecutionContext(
            room_path=self.room, run_dir=self.run_dir, project=self._project_entry(), judge_adapter=judge_adapter
        )

    def _decide(self, requested_action=None) -> PlanningEnvelope:
        room_input = assemble_room_input(self.room, self._project_entry(), requested_action=requested_action)
        return PlanningEnvelope(input=room_input, decision=decide_room(room_input))


class ReservedActionExecutionTests(CohortExecutorTestBase):
    def test_reserved_action_halt_upserts_idempotent_auth_item(self):
        envelope = self._decide(requested_action="merge")
        self.assertEqual("HALT", envelope.decision.decision)
        record = execute(envelope, self._context())
        self.assertTrue(record.mutated)
        self.assertIsNotNone(record.auth_item_id)

        queue = _read_json(self.room / "auth-queue.json")
        matching = [item for item in queue["items"] if item["id"] == record.auth_item_id]
        self.assertEqual(1, len(matching))

        # Replaying does not duplicate.
        envelope2 = self._decide(requested_action="merge")
        record2 = execute(envelope2, self._context())
        self.assertEqual(record.auth_item_id, record2.auth_item_id)
        queue_after = _read_json(self.room / "auth-queue.json")
        matching_after = [item for item in queue_after["items"] if item["id"] == record.auth_item_id]
        self.assertEqual(1, len(matching_after), "HALT replay must not append a duplicate auth item")

    def test_reserved_action_never_mutates_state_or_result(self):
        state_before = _read_json(self.room / "state.json")
        envelope = self._decide(requested_action="deploy")
        execute(envelope, self._context())
        state_after = _read_json(self.room / "state.json")
        self.assertEqual(state_before["status"], state_after["status"])


class RouteJudgeExecutionTests(CohortExecutorTestBase):
    def test_route_judge_invokes_adapter_and_attaches_verdict(self):
        self._attach_candidate()
        envelope = self._decide()
        self.assertEqual("ROUTE_JUDGE", envelope.decision.decision)
        adapter = DeterministicFakeJudgeAdapter(model_id="independent-judge-v1", default_verdict="allow")
        record = execute(envelope, self._context(judge_adapter=adapter))
        self.assertTrue(record.mutated)
        self.assertEqual([], validate_room(self.room))

        result = _read_json(self.sprint_dir / "RESULT.json")
        verdict_outputs = [o for o in result["outputs"] if o["kind"] == "judge_verdict"]
        self.assertEqual(1, len(verdict_outputs))

    def test_route_judge_rejects_adapter_sharing_doer_model(self):
        self._attach_candidate(doer_model_id="shared-model")
        envelope = self._decide()
        adapter = DeterministicFakeJudgeAdapter(model_id="shared-model")
        with self.assertRaises(Exception):
            execute(envelope, self._context(judge_adapter=adapter))

    def test_route_judge_without_configured_adapter_is_a_no_op(self):
        self._attach_candidate()
        envelope = self._decide()
        record = execute(envelope, self._context(judge_adapter=None))
        self.assertFalse(record.mutated)


class SealResultExecutionTests(CohortExecutorTestBase):
    def _reach_seal(self) -> PlanningEnvelope:
        self._attach_candidate()
        self._populate_tokens()
        adapter = DeterministicFakeJudgeAdapter(model_id="independent-judge-v1", default_verdict="allow")
        judge_envelope = self._decide()
        execute(judge_envelope, self._context(judge_adapter=adapter))
        return self._decide()

    def test_seal_result_closes_the_room_on_success(self):
        envelope = self._reach_seal()
        self.assertEqual("SEAL_RESULT", envelope.decision.decision)
        record = execute(envelope, self._context())
        self.assertTrue(record.closed, "green allow candidate must close on seal")

        state = _read_json(self.room / "state.json")
        self.assertEqual("CLOSED", state["status"])
        self.assertEqual("build", state["active_sprint"], "active_sprint is retained for sealed-result inspection")

        result = _read_json(self.sprint_dir / "RESULT.json")
        close_gates = [g for g in result["verification"] if g["name"] == "frontier-run close validation"]
        self.assertEqual(1, len(close_gates))
        self.assertEqual("passed", close_gates[0]["outcome"])

    def test_seal_result_is_a_real_frontier_run_close(self):
        envelope = self._reach_seal()
        execute(envelope, self._context())
        self.assertEqual([], validate_room(self.room, close=True))

    def test_orphaned_close_report_from_an_interrupted_attempt_is_replaced_not_fatal(self):
        """Simulates a crash between attach_output's physical file copy and
        its RESULT.json registration (the MAJOR error-resumability finding
        from the required adversarial review): an orphaned, unregistered
        report with stale content must not make the retry raise an uncaught
        ContractError."""
        envelope = self._reach_seal()
        outputs_dir = self.sprint_dir / "OUTPUTS"
        outputs_dir.mkdir(exist_ok=True)
        (outputs_dir / "close-validation-report.json").write_text(
            json.dumps({"command": "stale, from an interrupted attempt", "outcome": "failed", "errors": ["stale"]}),
            encoding="utf-8",
        )
        # Not present in RESULT.json's outputs list — this is the orphan.
        result = _read_json(self.sprint_dir / "RESULT.json")
        self.assertFalse(any(o.get("path") == "OUTPUTS/close-validation-report.json" for o in result.get("outputs", [])))

        record = execute(envelope, self._context())  # must not raise
        self.assertTrue(record.closed)
        self.assertEqual([], validate_room(self.room, close=True))

    def test_failed_close_gate_upserts_candidate_bound_auth_item_and_does_not_close(self):
        envelope = self._reach_seal()
        # Sabotage: leave TOKENS.csv present (so plain, non-close validation
        # used by attach_output still passes) but strip its data rows, which
        # only the close-only token reconciliation gate rejects.
        (self.sprint_dir / "TOKENS.csv").write_text("phase,model,tokens_in,tokens_out,notes\n", encoding="utf-8")
        record = execute(envelope, self._context())
        self.assertFalse(record.closed)
        self.assertIsNotNone(record.auth_item_id)
        state = _read_json(self.room / "state.json")
        self.assertNotEqual("CLOSED", state["status"])

    def test_failed_close_is_dominated_by_its_own_open_block_and_never_retries_unchanged(self):
        envelope = self._reach_seal()
        (self.sprint_dir / "TOKENS.csv").write_text("phase,model,tokens_in,tokens_out,notes\n", encoding="utf-8")
        record1 = execute(envelope, self._context())
        self.assertIsNotNone(record1.auth_item_id)

        # The next tick must be dominated by the open block it just opened —
        # it must never mark green or silently retry the unchanged seal.
        next_envelope = self._decide()
        self.assertEqual("SKIP_ROOM", next_envelope.decision.decision)
        record2 = execute(next_envelope, self._context())
        self.assertFalse(record2.mutated)

        queue = _read_json(self.room / "auth-queue.json")
        matching = [item for item in queue["items"] if item["id"] == record1.auth_item_id]
        self.assertEqual(1, len(matching), "the close-gate-failed auth item must not be duplicated")

    def test_replaying_the_identical_failed_seal_does_not_duplicate_the_auth_item(self):
        envelope = self._reach_seal()
        (self.sprint_dir / "TOKENS.csv").write_text("phase,model,tokens_in,tokens_out,notes\n", encoding="utf-8")
        record1 = execute(envelope, self._context())
        # Replay the exact same (stale) envelope again, as a crash/restart
        # recovery scenario would: same candidate, same failure.
        record2 = execute(envelope, self._context())
        self.assertEqual(record1.auth_item_id, record2.auth_item_id)
        queue = _read_json(self.room / "auth-queue.json")
        matching = [item for item in queue["items"] if item["id"] == record1.auth_item_id]
        self.assertEqual(1, len(matching))


class AgentRoutePlaceholderTests(CohortExecutorTestBase):
    def test_route_frontier_coder_is_recorded_without_mutation(self):
        envelope = self._decide()
        self.assertEqual("ROUTE_FRONTIER_CODER", envelope.decision.decision)
        state_before = _read_json(self.room / "state.json")
        record = execute(envelope, self._context())
        self.assertFalse(record.mutated)
        state_after = _read_json(self.room / "state.json")
        self.assertEqual(state_before, state_after)


class AdvanceAndCompleteEpicTests(unittest.TestCase):
    """Uses a graph-enabled portfolio project to exercise ADVANCE_EPIC and
    COMPLETE_EPIC."""

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.room = init_room(
            self.project,
            project_name="Graph Project",
            repository="https://github.com/example/graph",
            project_ref=SHA_A,
            canonical_path=str(self.project),
            governance_ref=SHA_B,
        )
        self.sprint_dir = init_sprint(
            self.room,
            sprint_id="architecture",
            objective="Design",
            success_criterion="Design lands",
            isolation_mode="git_worktree",
            work_path=str(self.root / "worktrees" / "architecture"),
            branch="frontier/architecture",
        )
        self.run_dir = self.root / "portfolio"
        init_portfolio_run(self.run_dir, run_id="window-1", governance_ref=SHA_B)
        add_room(self.run_dir, room=self.room, priority=1)
        run_path = self.run_dir / "portfolio-run.json"
        document = _read_json(run_path)
        document["projects"][0]["sprints"] = [
            {"sprint_id": "architecture", "depends_on": []},
            {"sprint_id": "build", "depends_on": ["architecture"]},
        ]
        _write_json(run_path, document)

    def tearDown(self):
        self.tempdir.cleanup()

    def _project_entry(self) -> dict:
        return _read_json(self.run_dir / "portfolio-run.json")["projects"][0]

    def _close_architecture_sprint(self) -> None:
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
        report_path = self.root / "close-validation-report.json"
        report_path.write_text(
            json.dumps({"command": close_command, "outcome": "passed", "errors": []}) + "\n", encoding="utf-8"
        )
        attach_output(self.room, report_path, kind="close-validation-report", name="close-validation-report.json")
        state_path = self.room / "state.json"
        state = _read_json(state_path)
        state["status"] = "CLOSED"
        _write_json(state_path, state)

    def test_advance_epic_points_portfolio_to_next_node_and_resets_room(self):
        self._close_architecture_sprint()
        room_input = assemble_room_input(self.room, self._project_entry())
        decision = decide_room(room_input)
        self.assertEqual("ADVANCE_EPIC", decision.decision)
        envelope = PlanningEnvelope(input=room_input, decision=decision)
        record = execute(envelope, ExecutionContext(room_path=self.room, run_dir=self.run_dir, project=self._project_entry()))
        self.assertTrue(record.mutated)

        document = _read_json(self.run_dir / "portfolio-run.json")
        self.assertEqual("build", document["projects"][0]["sprint_id"])
        state = _read_json(self.room / "state.json")
        self.assertIsNone(state["active_sprint"])
        self.assertEqual("READY", state["status"])

    def test_ready_graph_tick_is_valid_per_portfolio_validator(self):
        self._close_architecture_sprint()
        room_input = assemble_room_input(self.room, self._project_entry())
        decision = decide_room(room_input)
        execute(
            PlanningEnvelope(input=room_input, decision=decision),
            ExecutionContext(room_path=self.room, run_dir=self.run_dir, project=self._project_entry()),
        )
        self.assertEqual([], validate_portfolio_run(self.run_dir))

    def test_complete_epic_marks_project_complete_once_every_node_is_sealed(self):
        # Simulate a one-node graph that is already fully sealed.
        run_path = self.run_dir / "portfolio-run.json"
        document = _read_json(run_path)
        document["projects"][0]["sprints"] = [{"sprint_id": "architecture", "depends_on": []}]
        _write_json(run_path, document)
        self._close_architecture_sprint()

        room_input = assemble_room_input(self.room, self._project_entry())
        decision = decide_room(room_input)
        self.assertEqual("COMPLETE_EPIC", decision.decision)
        envelope = PlanningEnvelope(input=room_input, decision=decision)
        record = execute(envelope, ExecutionContext(room_path=self.room, run_dir=self.run_dir, project=self._project_entry()))
        self.assertTrue(record.mutated)
        document_after = _read_json(run_path)
        self.assertEqual("complete", document_after["projects"][0]["status"])

    def test_crash_between_advance_epics_two_writes_never_blocks_the_portfolio(self):
        """A crash right after state.json flips to READY but before
        portfolio-run.json's cursor advances must not permanently wedge
        validate_portfolio_run (the BLOCKER finding from the required
        adversarial review)."""
        self._close_architecture_sprint()
        # Simulate exactly the state a crash between the two writes leaves:
        # state.json already READY/no-active-sprint, portfolio-run.json
        # still pointing at the just-closed "architecture" sprint.
        state_path = self.room / "state.json"
        state = _read_json(state_path)
        state["active_sprint"] = None
        state["status"] = "READY"
        _write_json(state_path, state)

        # The portfolio must still validate despite the mismatch, because
        # this is the tolerated READY-graph-tick shape.
        self.assertEqual([], validate_portfolio_run(self.run_dir))

        # And a fresh run_cohort() call must self-heal the stale cursor
        # before doing anything else.
        from frontier_run.cohort_executor import run_cohort

        errors, records = run_cohort(self.run_dir, once=True)
        self.assertEqual([], errors)
        document = _read_json(self.run_dir / "portfolio-run.json")
        self.assertEqual("build", document["projects"][0]["sprint_id"])

    def test_crash_recovery_does_not_disturb_an_already_consistent_portfolio(self):
        from frontier_run.cohort_executor import _reconcile_stale_portfolio_cursors

        self._close_architecture_sprint()
        execute(
            PlanningEnvelope(input=assemble_room_input(self.room, self._project_entry()), decision=decide_room(assemble_room_input(self.room, self._project_entry()))),
            ExecutionContext(room_path=self.room, run_dir=self.run_dir, project=self._project_entry()),
        )
        before = _read_json(self.run_dir / "portfolio-run.json")
        repaired = _reconcile_stale_portfolio_cursors(self.run_dir)
        after = _read_json(self.run_dir / "portfolio-run.json")
        self.assertEqual([], repaired)
        self.assertEqual(before, after)


class WalkCohortTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.projects = []
        self.run_dir = self.root / "portfolio"
        init_portfolio_run(self.run_dir, run_id="window-1", governance_ref=SHA_B)
        for index, name in enumerate(["alpha", "beta"], start=1):
            project_dir = self.root / name
            project_dir.mkdir()
            room = init_room(
                project_dir,
                project_name=name.title(),
                repository=f"https://github.com/example/{name}",
                project_ref=SHA_A,
                canonical_path=str(project_dir),
                governance_ref=SHA_B,
            )
            init_sprint(
                room,
                sprint_id="build",
                objective="Build",
                success_criterion="Tests pass",
                isolation_mode="git_worktree",
                work_path=str(self.root / "worktrees" / name),
                branch=f"frontier/{name}",
            )
            add_room(self.run_dir, room=room, priority=index)
            self.projects.append(room)

    def tearDown(self):
        self.tempdir.cleanup()

    def test_walk_cohort_visits_projects_in_priority_order(self):
        envelopes = list(walk_cohort(self.run_dir))
        self.assertEqual(2, len(envelopes))
        self.assertEqual("alpha", envelopes[0].input.room_id)
        self.assertEqual("beta", envelopes[1].input.room_id)

    def test_walk_cohort_is_deterministic_across_two_passes(self):
        first = [e.decision.to_dict() for e in walk_cohort(self.run_dir)]
        second = [e.decision.to_dict() for e in walk_cohort(self.run_dir)]
        self.assertEqual(first, second)

    def test_walk_cohort_skips_complete_projects(self):
        run_path = self.run_dir / "portfolio-run.json"
        document = _read_json(run_path)
        document["projects"][0]["status"] = "complete"
        _write_json(run_path, document)
        envelopes = list(walk_cohort(self.run_dir))
        self.assertEqual(["beta"], [e.input.room_id for e in envelopes])


if __name__ == "__main__":
    unittest.main()
