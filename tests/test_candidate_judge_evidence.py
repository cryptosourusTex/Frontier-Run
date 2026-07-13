"""Tests for candidate-provenance and judge_verdict output kinds."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from frontier_run.contracts import ContractError, attach_output, init_room, init_sprint, validate_room


SHA_A = "a" * 40
SHA_B = "b" * 40
CANDIDATE_COMMIT = "1" * 40


class CandidateJudgeEvidenceTests(unittest.TestCase):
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

    def tearDown(self):
        self.tempdir.cleanup()

    def _write(self, name: str, content) -> Path:
        path = self.root / name
        path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
        return path

    def _attach_verifier_report(self) -> None:
        # Pre-populate OUTPUTS/verifier-report.json by attaching a throwaway
        # generic output, then reference it as evidence.
        report = self._write("verifier-report.json", {"command": "python -m unittest", "outcome": "passed"})
        attach_output(self.room, report, kind="verifier-report", name="verifier-report.json")

    def _evidence_ref(self) -> dict:
        digest_path = self.sprint_dir / "OUTPUTS" / "verifier-report.json"
        import hashlib

        digest = "sha256:" + hashlib.sha256(digest_path.read_bytes()).hexdigest()
        return {"path": "OUTPUTS/verifier-report.json", "digest": digest}

    def _candidate_document(self, **overrides) -> dict:
        base = {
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
        base.update(overrides)
        return base

    def _verdict_document(self, verdict="allow", **overrides) -> dict:
        base = {
            "schema_version": "frontier-run/judge-verdict-v1",
            "room_id": "example-project",
            "sprint_id": "build",
            "verdict": verdict,
            "judged_commit": CANDIDATE_COMMIT,
            "judge_model_id": "independent-judge-v1",
            "evidence_ref": self._evidence_ref(),
            "rationale": "A stable, non-blank rationale.",
        }
        base.update(overrides)
        return base

    def _attach_candidate(self, **overrides) -> dict:
        self._attach_verifier_report()
        artifact = self._write("candidate-provenance.json", self._candidate_document(**overrides))
        return attach_output(self.room, artifact, kind="candidate-provenance")

    # -- candidate-provenance -------------------------------------------------

    def test_valid_candidate_provenance_attaches_and_validates(self):
        output = self._attach_candidate()
        self.assertEqual("frontier-run/candidate-provenance-v1", output["schema_version"])
        self.assertEqual([], validate_room(self.room))

    def test_duplicate_candidate_binding_rejected(self):
        output = self._attach_candidate()
        second = self._write("candidate-provenance-2.json", self._candidate_document(doer_model_id="a-different-doer"))
        with self.assertRaisesRegex(ContractError, "already binds"):
            attach_output(self.room, second, kind="candidate-provenance", name="candidate-provenance-2.json")

    def test_candidate_room_binding_mismatch_rejected(self):
        self._attach_verifier_report()
        artifact = self._write("candidate-provenance.json", self._candidate_document(room_id="other-room"))
        with self.assertRaisesRegex(ContractError, "room_id"):
            attach_output(self.room, artifact, kind="candidate-provenance")

    def test_candidate_sprint_binding_mismatch_rejected(self):
        self._attach_verifier_report()
        artifact = self._write("candidate-provenance.json", self._candidate_document(sprint_id="other-sprint"))
        with self.assertRaisesRegex(ContractError, "sprint_id"):
            attach_output(self.room, artifact, kind="candidate-provenance")

    def test_candidate_commit_must_be_full_sha(self):
        self._attach_verifier_report()
        artifact = self._write("candidate-provenance.json", self._candidate_document(candidate_commit="main"))
        with self.assertRaisesRegex(ContractError, "candidate_commit"):
            attach_output(self.room, artifact, kind="candidate-provenance")

    def test_candidate_blank_doer_model_rejected(self):
        self._attach_verifier_report()
        artifact = self._write("candidate-provenance.json", self._candidate_document(doer_model_id=" "))
        with self.assertRaisesRegex(ContractError, "doer_model_id"):
            attach_output(self.room, artifact, kind="candidate-provenance")

    def test_candidate_tampered_evidence_digest_rejected(self):
        self._attach_verifier_report()
        artifact = self._write(
            "candidate-provenance.json",
            self._candidate_document(evidence_ref={"path": "OUTPUTS/verifier-report.json", "digest": "sha256:" + "0" * 64}),
        )
        with self.assertRaisesRegex(ContractError, "digest"):
            attach_output(self.room, artifact, kind="candidate-provenance")

    def test_candidate_evidence_escaping_outputs_rejected(self):
        self._attach_verifier_report()
        artifact = self._write(
            "candidate-provenance.json",
            self._candidate_document(evidence_ref={"path": "OUTPUTS/../secret", "digest": "sha256:" + "0" * 64}),
        )
        with self.assertRaisesRegex(ContractError, "evidence"):
            attach_output(self.room, artifact, kind="candidate-provenance")

    def test_candidate_tampering_detected_on_revalidate(self):
        self._attach_candidate()
        (self.sprint_dir / "OUTPUTS" / "candidate-provenance.json").write_text("{}\n")
        errors = validate_room(self.room)
        self.assertTrue(any("candidate-provenance" in error for error in errors))

    # -- judge_verdict ---------------------------------------------------------

    def test_valid_judge_verdict_attaches_and_validates(self):
        self._attach_candidate()
        artifact = self._write("judge-verdict.json", self._verdict_document())
        output = attach_output(self.room, artifact, kind="judge_verdict")
        self.assertEqual("frontier-run/judge-verdict-v1", output["schema_version"])
        self.assertEqual([], validate_room(self.room))

    def test_judge_verdict_without_retained_candidate_rejected(self):
        self._attach_verifier_report()
        artifact = self._write("judge-verdict.json", self._verdict_document())
        with self.assertRaisesRegex(ContractError, "retained candidate"):
            attach_output(self.room, artifact, kind="judge_verdict")

    def test_judge_doer_identity_collision_rejected(self):
        self._attach_candidate(doer_model_id="same-model")
        artifact = self._write("judge-verdict.json", self._verdict_document(judge_model_id="same-model"))
        with self.assertRaisesRegex(ContractError, "independence"):
            attach_output(self.room, artifact, kind="judge_verdict")

    def test_judge_verdict_enum_enforced(self):
        self._attach_candidate()
        artifact = self._write("judge-verdict.json", self._verdict_document(verdict="approve"))
        with self.assertRaisesRegex(ContractError, "verdict"):
            attach_output(self.room, artifact, kind="judge_verdict")

    def test_judge_verdict_commit_mismatch_rejected(self):
        self._attach_candidate()
        artifact = self._write("judge-verdict.json", self._verdict_document(judged_commit="2" * 40))
        with self.assertRaisesRegex(ContractError, "retained candidate"):
            attach_output(self.room, artifact, kind="judge_verdict")

    def test_judge_verdict_blank_rationale_rejected(self):
        self._attach_candidate()
        artifact = self._write("judge-verdict.json", self._verdict_document(rationale=" "))
        with self.assertRaisesRegex(ContractError, "rationale"):
            attach_output(self.room, artifact, kind="judge_verdict")

    def test_duplicate_verdict_binding_rejected(self):
        self._attach_candidate()
        first = self._write("judge-verdict.json", self._verdict_document())
        attach_output(self.room, first, kind="judge_verdict", name="judge-verdict-1.json")
        second = self._write("judge-verdict-2.json", self._verdict_document(rationale="A second, different rationale."))
        with self.assertRaisesRegex(ContractError, "already binds"):
            attach_output(self.room, second, kind="judge_verdict", name="judge-verdict-2.json")

    def test_judge_verdict_tampering_detected_on_revalidate(self):
        self._attach_candidate()
        artifact = self._write("judge-verdict.json", self._verdict_document())
        output = attach_output(self.room, artifact, kind="judge_verdict")
        (self.sprint_dir / output["path"]).write_text(
            json.dumps(self._verdict_document(judge_model_id="frontier-coder-v1")) + "\n"
        )
        errors = validate_room(self.room)
        self.assertTrue(any("judge_verdict" in error or "independence" in error for error in errors))

    def test_symlinked_evidence_rejected(self):
        self._attach_verifier_report()
        symlink_path = self.sprint_dir / "OUTPUTS" / "sneaky.json"
        symlink_path.symlink_to(self.sprint_dir / "OUTPUTS" / "verifier-report.json")
        artifact = self._write(
            "candidate-provenance.json",
            self._candidate_document(
                evidence_ref={
                    "path": "OUTPUTS/sneaky.json",
                    "digest": "sha256:" + __import__("hashlib").sha256((self.sprint_dir / "OUTPUTS" / "verifier-report.json").read_bytes()).hexdigest(),
                }
            ),
        )
        with self.assertRaisesRegex(ContractError, "evidence"):
            attach_output(self.room, artifact, kind="candidate-provenance")


if __name__ == "__main__":
    unittest.main()
