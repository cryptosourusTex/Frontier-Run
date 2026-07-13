"""End-to-end tests for `frontier-run run-cohort`, driven through the CLI."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from frontier_run.cli import main
from frontier_run.contracts import _read_json, _write_json, attach_output, init_room, init_sprint
from frontier_run.portfolio import add_room, init_portfolio_run


SHA_A = "a" * 40
SHA_B = "b" * 40
CANDIDATE_COMMIT = "1" * 40


class RunCohortCliTests(unittest.TestCase):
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

    def _attach_candidate(self) -> None:
        report = self._write("verifier-report.json", {"command": "python -m unittest", "outcome": "passed"})
        attach_output(self.room, report, kind="verifier-report", name="verifier-report.json")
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
        artifact = self._write("candidate-provenance.json", document)
        attach_output(self.room, artifact, kind="candidate-provenance")
        result_path = self.sprint_dir / "RESULT.json"
        result = _read_json(result_path)
        result["landing"]["result_ref"] = CANDIDATE_COMMIT
        result["verification"] = [
            {"name": "candidate verifier", "command": "python -m unittest", "outcome": "passed", "evidence": "OUTPUTS/verifier-report.json"}
        ]
        result["tokens"] = {"input": 10, "output": 5, "total": 15}
        _write_json(result_path, result)
        with (self.sprint_dir / "TOKENS.csv").open("a", encoding="utf-8") as handle:
            handle.write("build,frontier-coder-v1,10,5,candidate build\n")

    def _run(self, *args: str) -> tuple[int, str]:
        buffer = StringIO()
        with patch("sys.stdout", buffer):
            exit_code = main(list(args))
        return exit_code, buffer.getvalue()

    def test_once_on_fresh_active_room_routes_frontier_coder(self):
        exit_code, output = self._run("run-cohort", str(self.run_dir), "--once")
        self.assertEqual(0, exit_code)
        self.assertIn("ROUTE_FRONTIER_CODER", output)

    def test_once_is_deterministic(self):
        _, first = self._run("run-cohort", str(self.run_dir), "--once")
        _, second = self._run("run-cohort", str(self.run_dir), "--once")
        self.assertEqual(first, second)

    def test_once_evaluates_at_most_one_decision_per_room(self):
        self._attach_candidate()
        exit_code, output = self._run(
            "run-cohort", str(self.run_dir), "--once", "--judge-adapter", "deterministic-fake-allow"
        )
        self.assertEqual(0, exit_code)
        lines = [line for line in output.strip().splitlines() if line.startswith("example-project:")]
        self.assertEqual(1, len(lines), "exactly one decision for the single eligible room")
        self.assertIn("ROUTE_JUDGE", lines[0])

    def test_full_loop_without_once_seals_a_green_allow_candidate(self):
        self._attach_candidate()
        exit_code, output = self._run("run-cohort", str(self.run_dir), "--judge-adapter", "deterministic-fake-allow")
        self.assertEqual(0, exit_code)
        self.assertIn("SEAL_RESULT", output)
        state = _read_json(self.room / "state.json")
        self.assertEqual("CLOSED", state["status"])

    def test_invalid_portfolio_halts_before_any_work(self):
        run_path = self.run_dir / "portfolio-run.json"
        document = _read_json(run_path)
        document["status"] = "not-a-real-status"
        _write_json(run_path, document)
        exit_code, output = self._run("run-cohort", str(self.run_dir), "--once")
        self.assertEqual(1, exit_code)

    def test_unknown_judge_adapter_name_is_rejected(self):
        exit_code, output = self._run("run-cohort", str(self.run_dir), "--once", "--judge-adapter", "gpt-5-nonsense")
        self.assertEqual(2, exit_code)


if __name__ == "__main__":
    unittest.main()
