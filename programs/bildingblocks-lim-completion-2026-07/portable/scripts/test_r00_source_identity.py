from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = ROOT / "frontier/runners/r00_source_identity.py"
SPEC = importlib.util.spec_from_file_location("r00_source_identity", RUNNER_PATH)
assert SPEC and SPEC.loader
r00 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(r00)


class R00SourceIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.policy = r00.load_policy()
        cls.valid = r00._load_fixture(cls.policy["fixtures"]["positive"])

    def test_positive_fixture_is_exactly_valid(self) -> None:
        self.assertEqual([], r00.validate_normalized(self.valid, self.policy))

    def test_exact_31_id_partition_and_26_4_1_counts(self) -> None:
        partitions = self.policy["finding_register"]["partitions"]
        self.assertEqual({"lim": 12, "bildingblocks": 14, "cross-project": 5}, {
            name: len(ids) for name, ids in partitions.items()
        })
        all_ids = [finding_id for ids in partitions.values() for finding_id in ids]
        self.assertEqual(31, len(all_ids))
        self.assertEqual(31, len(set(all_ids)))
        counts = {"CONFIRMED": 0, "CHANGED": 0, "RESOLVED": 0}
        for project in self.valid["projects"].values():
            for finding in project["findings"]:
                counts[finding["disposition"]] += 1
        self.assertEqual({"CONFIRMED": 26, "CHANGED": 4, "RESOLVED": 1}, counts)

    def test_baseline_and_adversarial_suites_require_exact_codes(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, r00.phase_baseline(self.policy))
            self.assertEqual(0, r00.phase_negative(self.policy))
        suite = r00._load_fixture(self.policy["fixtures"]["negative"])
        for case in suite["cases"]:
            mutated = r00.apply_mutation(self.valid, case)
            self.assertEqual(sorted(case["expected_error_codes"]), r00.validate_normalized(mutated, self.policy), case["id"])

    def test_current_candidate_fixed_paths_are_integrity_valid(self) -> None:
        candidate = r00.load_candidate(self.policy, live_override=self.valid["live"])
        self.assertEqual([], r00.validate_normalized(candidate, self.policy))

    def test_candidate_is_valid_but_requires_judgment(self) -> None:
        sink = io.StringIO()
        with mock.patch.object(r00, "collect_live_facts", return_value=copy.deepcopy(self.valid["live"])):
            with contextlib.redirect_stdout(sink):
                self.assertEqual(2, r00.phase_candidate(self.policy))
        output = sink.getvalue()
        self.assertIn("EVIDENCE_VALID_NOT_JUDGED", output)
        self.assertIn("JUDGMENT_REQUIRED", output)
        self.assertNotIn("PASS", output)

    def test_full_suite_stays_blocked_on_unjudged_candidate(self) -> None:
        sink = io.StringIO()
        with mock.patch.object(r00, "collect_live_facts", return_value=copy.deepcopy(self.valid["live"])):
            with contextlib.redirect_stdout(sink):
                self.assertEqual(2, r00.phase_full_suite(self.policy))
        self.assertIn("JUDGMENT_REQUIRED", sink.getvalue())

    def test_missing_live_binding_is_blocked(self) -> None:
        names = [source["environment"] for source in self.policy["sources"].values()]
        with mock.patch.dict(os.environ, {name: "" for name in names}, clear=False):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(2, r00.phase_candidate(self.policy))

    def test_bound_input_safety_rejects_traversal_symlink_duplicate_keys_and_hardlinks(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "real").mkdir()
            (root / "real/value.json").write_text("{}", encoding="utf-8")
            (root / "link").symlink_to(root / "real", target_is_directory=True)
            with self.assertRaises(r00.OracleError) as traversal:
                r00._safe_regular_bytes(root, "../value.json", limit=100)
            self.assertEqual("E_PATH", traversal.exception.code)
            with self.assertRaises(r00.OracleError) as symlink:
                r00._safe_regular_bytes(root, "link/value.json", limit=100)
            self.assertEqual("E_SYMLINK", symlink.exception.code)
            (root / "duplicate.json").write_text('{"a":1,"a":2}', encoding="utf-8")
            with self.assertRaises(r00.OracleError) as caught:
                r00._load_json(root, "duplicate.json")
            self.assertEqual("E_JSON_DUPLICATE", caught.exception.code)
            original = root / "value.json"
            linked = root / "linked.json"
            original.write_text("{}", encoding="utf-8")
            os.link(original, linked)
            with self.assertRaises(r00.OracleError) as caught:
                r00._safe_regular_bytes(root, "value.json", limit=100)
            self.assertEqual("E_HARDLINK", caught.exception.code)

    def test_live_git_facts_use_read_only_timeout_bounded_commands(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp) / "repo"
            repo.mkdir()
            subprocess.run(
                ["/usr/bin/git", "init", "--template=", "-b", "main"],
                cwd=repo, check=True, stdout=subprocess.DEVNULL,
            )
            subprocess.run(["/usr/bin/git", "config", "core.hooksPath", "/dev/null"], cwd=repo, check=True)
            subprocess.run(["/usr/bin/git", "config", "user.name", "fixture"], cwd=repo, check=True)
            subprocess.run(["/usr/bin/git", "config", "user.email", "fixture@example.invalid"], cwd=repo, check=True)
            (repo / "value.txt").write_text("value\n", encoding="utf-8")
            subprocess.run(["/usr/bin/git", "add", "value.txt"], cwd=repo, check=True)
            subprocess.run(["/usr/bin/git", "commit", "-m", "fixture"], cwd=repo, check=True, stdout=subprocess.DEVNULL)
            subprocess.run(
                ["/usr/bin/git", "remote", "add", "origin", "https://github.com/example/repo"],
                cwd=repo, check=True,
            )
            subprocess.run(
                ["/usr/bin/git", "update-ref", "refs/remotes/origin/main", "HEAD"],
                cwd=repo, check=True,
            )
            policy = copy.deepcopy(self.policy)
            environment: dict[str, str] = {}
            for name in ("frontier_run", "lim", "bildingblocks"):
                env_name = f"WORKROOM_TEST_{name.upper()}"
                policy["sources"][name]["environment"] = env_name
                policy["sources"][name]["branch"] = "main"
                environment[env_name] = str(repo.resolve())
            with mock.patch.dict(os.environ, environment, clear=False):
                facts = r00.collect_live_facts(policy)
            self.assertTrue(all(item["clean"] for item in facts.values()))
            (repo / "dirty.txt").write_text("dirty\n", encoding="utf-8")
            with mock.patch.dict(os.environ, environment, clear=False):
                facts = r00.collect_live_facts(policy)
            self.assertTrue(all(not item["clean"] for item in facts.values()))


if __name__ == "__main__":
    unittest.main()
