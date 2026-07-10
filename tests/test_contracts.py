import json
import tempfile
import unittest
from pathlib import Path

from frontier_run.contracts import ContractError, init_room, init_sprint, validate_room
from frontier_run.portfolio import add_room, init_portfolio_run, validate_portfolio_run


SHA_A = "a" * 40
SHA_B = "b" * 40
SHA_C = "c" * 40


class FrontierRunContractTests(unittest.TestCase):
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

    def tearDown(self):
        self.tempdir.cleanup()

    def _init_sprint(self):
        return init_sprint(
            self.room,
            sprint_id="run-1",
            objective="Preserve behavior while reducing code",
            success_criterion="All tests pass and source bytes decrease",
            isolation_mode="git_worktree",
            work_path=str(self.root / "worktrees" / "run-1"),
            branch="frontier/run-1",
        )

    def test_generated_room_is_valid(self):
        self._init_sprint()
        self.assertEqual([], validate_room(self.room))

    def test_mutable_governance_ref_is_rejected(self):
        data = json.loads((self.room / "room.json").read_text())
        data["governance"]["ref"] = "main"
        (self.room / "room.json").write_text(json.dumps(data))
        errors = validate_room(self.room)
        self.assertTrue(any("governance ref" in error for error in errors))

    def test_overlapping_isolation_is_rejected_at_creation(self):
        with self.assertRaisesRegex(ContractError, "must not overlap"):
            init_sprint(
                self.room,
                sprint_id="bad",
                objective="Unsafe",
                success_criterion="No source file changes",
                isolation_mode="sandbox",
                work_path=str(self.project / "sandbox"),
                branch="frontier/bad",
            )

    def test_close_requires_green_evidence(self):
        self._init_sprint()
        errors = validate_room(self.room, close=True)
        self.assertTrue(any("DONE or PARTIAL" in error for error in errors))
        self.assertTrue(any("verification" in error for error in errors))

    def test_complete_result_passes(self):
        sprint_dir = self._init_sprint()
        result_path = sprint_dir / "RESULT.json"
        result = json.loads(result_path.read_text())
        result.update(
            {
                "status": "DONE",
                "verification": [
                    {
                        "name": "contract gate",
                        "command": "python -m unittest",
                        "outcome": "passed",
                        "evidence": "artifacts/test.log",
                    }
                ],
                "tokens": {"input": 100, "output": 50, "total": 150},
                "next_step": "Request human promotion decision",
            }
        )
        result["landing"]["result_ref"] = SHA_C
        result_path.write_text(json.dumps(result, indent=2) + "\n")
        (sprint_dir / "TOKENS.csv").write_text(
            "phase,model,tokens_in,tokens_out,notes\nverify,frontier,100,50,complete\n"
        )
        self.assertEqual([], validate_room(self.room, close=True))

    def test_close_reconciles_token_log(self):
        sprint_dir = self._init_sprint()
        result = json.loads((sprint_dir / "RESULT.json").read_text())
        result.update(
            {
                "status": "DONE",
                "verification": [
                    {"name": "gate", "command": "check", "outcome": "passed", "evidence": "gate.json"}
                ],
                "tokens": {"input": 10, "output": 5, "total": 15},
            }
        )
        result["landing"]["result_ref"] = SHA_C
        (sprint_dir / "RESULT.json").write_text(json.dumps(result))
        (sprint_dir / "TOKENS.csv").write_text(
            "phase,model,tokens_in,tokens_out,notes\nverify,frontier,9,5,mismatch\n"
        )
        errors = validate_room(self.room, close=True)
        self.assertTrue(any("do not match" in error for error in errors))

    def test_portfolio_run_validates_attached_room(self):
        self._init_sprint()
        run_dir = self.root / "portfolio"
        init_portfolio_run(run_dir, run_id="window-1", governance_ref=SHA_B)
        add_room(run_dir, room=self.room, priority=1)
        self.assertEqual([], validate_portfolio_run(run_dir))

    def test_protocols_do_not_reference_legacy_room_names(self):
        root = Path(__file__).resolve().parents[1]
        forbidden = ("00_REGIME.md", "02_MISSION.md", "03_CONSTRAINTS.md", "05_OUTPUT_CONTRACT.md", "06_LOG.md")
        for path in root.glob("*.md"):
            text = path.read_text()
            for name in forbidden:
                self.assertNotIn(name, text, f"legacy room name returned in {path.name}")


if __name__ == "__main__":
    unittest.main()
