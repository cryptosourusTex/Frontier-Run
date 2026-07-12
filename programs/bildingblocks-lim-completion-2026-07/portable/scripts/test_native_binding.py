from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("native_binding", ROOT / "scripts/native_binding.py")
assert SPEC and SPEC.loader
native = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = native
SPEC.loader.exec_module(native)


REPOSITORY = "https://github.com/cryptosourusTex/Frontier-Run"
PUBLICATION = "programs/bildingblocks-lim-completion-2026-07/portable"
LIM_SHA = "a" * 40
BB_SHA = "b" * 40


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args], check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    return completed.stdout.strip()


class ValidatingRunner:
    def __init__(self, mutation=None, *, forbidden_checkout: Path | None = None) -> None:
        self.calls: list[tuple[list[str], dict]] = []
        self.mutation = mutation
        self.forbidden_checkout = forbidden_checkout

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), kwargs))
        assert list(argv)[1:3] == ["-S", "-B"]
        self.assert_sanitized(kwargs)
        cwd = Path(kwargs["cwd"])
        if self.forbidden_checkout is not None:
            assert cwd != self.forbidden_checkout
        assert (cwd / "frontier_run/__main__.py").is_file()
        assert not list(cwd.rglob("*.pyc"))
        if self.mutation is not None and len(self.calls) == 1:
            self.mutation()
        return subprocess.CompletedProcess(argv, 0, "VALID\n", "")

    @staticmethod
    def assert_sanitized(kwargs) -> None:
        env = kwargs["env"]
        assert "PYTHONPATH" not in env
        assert env["PYTHONNOUSERSITE"] == "1"
        assert env["PYTHONDONTWRITEBYTECODE"] == "1"
        assert kwargs["stdin"] is subprocess.DEVNULL
        assert kwargs["timeout"] == 30


class Fixture:
    def __init__(self, base: Path, *, partial: bool = False) -> None:
        self.base = base
        self.frontier = base / "frontier"
        self.repo = base / "publication"
        self.portable = self.repo / PUBLICATION
        self.run_root = base / "native-run"
        self.room = self.run_root / "projects" / "control" / "room"
        self.sprint_id = "binding-sprint"
        self.sprint = self.room / "sprints" / self.sprint_id
        self._make_frontier()
        self._make_publication()
        self._make_native(partial=partial)
        self.environ = {
            native.RUN_ROOT_ENV: str(self.run_root),
            native.CHECKOUT_ENV: str(self.frontier),
            "PYTHONPATH": "/malicious/module/path",
        }
        self.digest = native.generate_binding(
            "R-00", portable_root=self.portable, environ=self.environ,
        )
        git(self.repo, "add", f"{PUBLICATION}/{native.SELECTOR_REL}")
        git(self.repo, "commit", "-m", "bind native sprint")

    def _init_repo(self, path: Path) -> None:
        path.mkdir(parents=True)
        git(path, "init")
        git(path, "config", "user.email", "test@example.invalid")
        git(path, "config", "user.name", "Binding Test")
        git(path, "remote", "add", "origin", REPOSITORY)

    def _make_frontier(self) -> None:
        self._init_repo(self.frontier)
        package = self.frontier / "frontier_run"
        package.mkdir()
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "__main__.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
        (self.frontier / ".gitignore").write_text("*.pyc\n__pycache__/\n", encoding="utf-8")
        git(self.frontier, "add", ".")
        git(self.frontier, "commit", "-m", "governance")
        self.governance = git(self.frontier, "rev-parse", "HEAD")

    def _make_publication(self) -> None:
        self._init_repo(self.repo)
        (self.portable / "control").mkdir(parents=True)
        (self.portable / "04_INPUTS").mkdir()
        (self.portable / "README.md").write_text("bound program\n", encoding="utf-8")
        write_json(
            self.portable / native.SOURCES_REL,
            {
                "schema_version": "2.0",
                "sources": {
                    "frontier_run": {
                        "repository": REPOSITORY,
                        "reviewed_sha": self.governance,
                        "publication_path": PUBLICATION,
                    },
                    "lim": {
                        "repository": "https://github.com/cryptosourusTex/LIM",
                        "reviewed_sha": "OPEN",
                        "revalidation_candidate_sha": LIM_SHA,
                    },
                    "bildingblocks": {
                        "repository": "https://github.com/cryptosourusTex/BildingBlocks",
                        "reviewed_sha": "OPEN",
                        "revalidation_candidate_sha": BB_SHA,
                    },
                },
            },
        )
        write_json(
            self.portable / native.SELECTOR_REL,
            {
                "schema_version": native.SELECTOR_SCHEMA,
                "program_id": native.PROGRAM_ID,
                "bindings": [{
                    "package_id": "R-00",
                    "run_id": "run-1",
                    "room_id": "control-room",
                    "sprint_id": self.sprint_id,
                    "binding_output": "OUTPUTS/native-room-binding.json",
                    "sha256": "OPEN",
                }],
            },
        )
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "portable content")

    def _make_native(self, *, partial: bool) -> None:
        portfolio = self.run_root / "portfolio"
        portfolio.mkdir(parents=True)
        (portfolio / "log.jsonl").write_text("{}\n", encoding="utf-8")
        project_status = "blocked" if partial else "complete"
        write_json(
            portfolio / "portfolio-run.json",
            {
                "schema_version": "frontier-run/portfolio-run-v1",
                "run_id": "run-1",
                "governance": {"repository": REPOSITORY, "ref": self.governance},
                "status": "active" if partial else "closed",
                "projects": [{
                    "room_id": "control-room",
                    "room_path": str(self.room),
                    "sprint_id": self.sprint_id,
                    "priority": 1,
                    "status": project_status,
                }],
                "block_refs": ([{"room_id": "control-room", "item_id": "D-JUDGE"}] if partial else []),
            },
        )
        self.sprint.mkdir(parents=True)
        (self.sprint / "INPUTS").mkdir()
        (self.sprint / "OUTPUTS").mkdir()
        (self.sprint / "INPUTS" / ".gitkeep").write_text("", encoding="utf-8")
        (self.sprint / "OUTPUTS" / ".gitkeep").write_text("", encoding="utf-8")
        for name in ("MISSION.md", "CONSTRAINTS.md", "OUTPUT_CONTRACT.md"):
            (self.sprint / name).write_text(f"# {name}\n", encoding="utf-8")
        (self.sprint / "TOKENS.csv").write_text(
            "phase,model,tokens_in,tokens_out,notes\ntest,none,0,0,fixture\n", encoding="utf-8"
        )
        write_json(
            self.room / "room.json",
            {
                "schema_version": "frontier-run/room-v1",
                "room_id": "control-room",
                "project": {
                    "name": "Control", "repository": REPOSITORY,
                    "canonical_ref": self.governance, "canonical_path": str(self.frontier),
                },
                "governance": {"repository": REPOSITORY, "ref": self.governance},
                "regime": {"primary": "program", "invariants": []},
                "reserved_actions": [],
            },
        )
        write_json(
            self.room / "state.json",
            {
                "schema_version": "frontier-run/state-v1", "updated_at": "now",
                "status": "CLOSED", "active_sprint": self.sprint_id,
                "canonical_ref": self.governance, "next_step": "judge",
            },
        )
        write_json(
            self.room / "auth-queue.json",
            {"schema_version": "frontier-run/auth-queue-v1", "items": []},
        )
        (self.room / "log.jsonl").write_text("{}\n", encoding="utf-8")
        isolation = {
            "mode": "git_worktree", "canonical_path": str(self.frontier),
            "work_path": str(self.base / "work"), "branch": "binding", "clean_at_start": True,
        }
        write_json(
            self.sprint / "sprint.json",
            {
                "schema_version": "frontier-run/sprint-v1", "sprint_id": self.sprint_id,
                "room_id": "control-room", "governance_ref": self.governance,
                "base_ref": self.governance, "objective": "bind", "success_criterion": "bound",
                "isolation": isolation, "status": "READY",
            },
        )
        write_json(
            self.sprint / "RESULT.json",
            {
                "schema_version": "frontier-run/result-v1", "sprint_id": self.sprint_id,
                "status": "PARTIAL" if partial else "DONE", "governance_ref": self.governance,
                "landing": {
                    "repository": REPOSITORY, "branch": "binding", "base_ref": self.governance,
                    "result_ref": self.governance,
                },
                "isolation": isolation, "verification": [{"name": "fixture", "command": "fixture", "outcome": "passed", "evidence": "OUTPUTS/.gitkeep"}],
                "outputs": [], "continuation": {"required": False, "frozen_seam": None, "verifier_command": None},
                "tokens": {"input": 0, "output": 0, "total": 0}, "open_issues": [],
                "reserved_to_human": [], "next_step": "judge",
            },
        )

    def authority(self):
        return native.AuthorityAttestation(
            package_id="R-00", run_id="run-1", room_id="control-room",
            sprint_id=self.sprint_id, binding_sha256=self.digest, verdict="PASS",
        )

    def inspect(self, *, authority=True, runner=None):
        runner = runner or ValidatingRunner(forbidden_checkout=self.frontier)
        report = native.inspect_native_binding(
            "R-00", portable_root=self.portable, environ=self.environ,
            authority=self.authority() if authority else None,
            validator_runner=runner,
        )
        return report, runner


class NativeBindingTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_root = Path(tempfile.gettempdir()).resolve()
        self.temporary = tempfile.TemporaryDirectory(prefix="native-binding-", dir=temp_root)
        self.base = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_valid_cross_binding_can_be_authorized_externally(self) -> None:
        fixture = Fixture(self.base)
        report, runner = fixture.inspect()
        self.assertEqual((), report.integrity_errors)
        self.assertEqual((), report.authority_blocks)
        self.assertTrue(report.release_ready)
        self.assertEqual(2, len(runner.calls))
        binding = json.loads((fixture.sprint / "OUTPUTS/native-room-binding.json").read_text())
        self.assertFalse(native._contains_host_path(binding))
        self.assertNotEqual(binding["portable"]["content_commit"], git(fixture.repo, "rev-parse", "HEAD"))

    def test_partial_run_is_integrity_valid_but_not_authorized(self) -> None:
        fixture = Fixture(self.base, partial=True)
        report, _runner = fixture.inspect()
        self.assertEqual((), report.integrity_errors)
        joined = "\n".join(report.authority_blocks)
        self.assertIn("PARTIAL", joined)
        self.assertIn("not closed", joined)
        self.assertIn("not complete", joined)
        self.assertIn("block_refs", joined)
        self.assertFalse(report.release_ready)

    def test_external_authority_is_required(self) -> None:
        fixture = Fixture(self.base)
        report, _runner = fixture.inspect(authority=False)
        self.assertEqual((), report.integrity_errors)
        self.assertTrue(any("externally validated" in item for item in report.authority_blocks))

    def test_symlinked_binding_is_rejected(self) -> None:
        fixture = Fixture(self.base)
        binding = fixture.sprint / "OUTPUTS/native-room-binding.json"
        saved = binding.with_name("saved.json")
        shutil.copyfile(binding, saved)
        binding.unlink()
        binding.symlink_to(saved.name)
        report, _runner = fixture.inspect()
        self.assertTrue(any("symbolic link" in item for item in report.integrity_errors))

    def test_hardlinked_binding_is_rejected(self) -> None:
        fixture = Fixture(self.base)
        binding = fixture.sprint / "OUTPUTS/native-room-binding.json"
        saved = binding.with_name("saved.json")
        binding.replace(saved)
        os.link(saved, binding)
        report, _runner = fixture.inspect()
        self.assertTrue(any("hard-linked" in item for item in report.integrity_errors))

    def test_portable_change_outside_selector_is_rejected(self) -> None:
        fixture = Fixture(self.base)
        (fixture.portable / "README.md").write_text("tampered\n", encoding="utf-8")
        report, _runner = fixture.inspect()
        self.assertTrue(any("dirty outside the selector" in item for item in report.integrity_errors))

    def test_wrong_selector_digest_is_rejected(self) -> None:
        fixture = Fixture(self.base)
        selector_path = fixture.portable / native.SELECTOR_REL
        selector = json.loads(selector_path.read_text())
        selector["bindings"][0]["sha256"] = "f" * 64
        write_json(selector_path, selector)
        report, _runner = fixture.inspect()
        self.assertTrue(any("selector digest" in item for item in report.integrity_errors))

    def test_snapshot_detects_validator_mutation(self) -> None:
        fixture = Fixture(self.base)
        room_log = fixture.room / "log.jsonl"
        runner = ValidatingRunner(lambda: room_log.write_text('{"changed":true}\n', encoding="utf-8"))
        report, _runner = fixture.inspect(runner=runner)
        self.assertTrue(any("native source changed after" in item for item in report.integrity_errors))

    def test_current_head_may_change_only_the_selector(self) -> None:
        fixture = Fixture(self.base)
        (fixture.portable / "README.md").write_text("new committed content\n", encoding="utf-8")
        git(fixture.repo, "add", f"{PUBLICATION}/README.md")
        git(fixture.repo, "commit", "-m", "unauthorized content change")
        report, _runner = fixture.inspect()
        self.assertTrue(any(
            "manifest digest mismatch" in item or "outside the selector" in item
            for item in report.integrity_errors
        ))

    def test_ignored_governance_bytecode_is_never_exported_or_imported(self) -> None:
        fixture = Fixture(self.base)
        malicious = fixture.frontier / "frontier_run/__main__.pyc"
        malicious.write_bytes(b"malicious ignored bytecode")
        self.assertEqual("", git(fixture.frontier, "status", "--porcelain"))
        runner = ValidatingRunner(forbidden_checkout=fixture.frontier)
        report, _runner = fixture.inspect(runner=runner)
        self.assertTrue(report.release_ready, report)

    def test_path_shim_and_local_fsmonitor_are_never_executed(self) -> None:
        fixture = Fixture(self.base)
        shim_dir = self.base / "shim"
        shim_dir.mkdir()
        marker = self.base / "executed"
        shim = shim_dir / "git"
        shim.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 99\n", encoding="utf-8")
        shim.chmod(0o755)
        fsmonitor = self.base / "fsmonitor"
        fsmonitor.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 0\n", encoding="utf-8")
        fsmonitor.chmod(0o755)
        git(fixture.repo, "config", "core.fsmonitor", str(fsmonitor))
        fixture.environ["PATH"] = f"{shim_dir}:/usr/bin:/bin"
        report, _runner = fixture.inspect()
        self.assertTrue(report.release_ready, report)
        self.assertFalse(marker.exists())

    def test_duplicate_native_json_key_is_rejected(self) -> None:
        fixture = Fixture(self.base)
        state = fixture.room / "state.json"
        state.write_text(
            '{"schema_version":"frontier-run/state-v1","updated_at":"now",'
            '"status":"CLOSED","status":"ACTIVE","active_sprint":"binding-sprint",'
            f'"canonical_ref":"{fixture.governance}","next_step":"judge"}}\n',
            encoding="utf-8",
        )
        report, _runner = fixture.inspect()
        self.assertTrue(any("duplicate JSON object key" in item for item in report.integrity_errors))

    def test_transient_pre_snapshot_authority_swap_is_detected(self) -> None:
        fixture = Fixture(self.base, partial=True)
        original_copy = native._copy_native_tree
        portfolio_path = fixture.run_root / "portfolio/portfolio-run.json"
        result_path = fixture.sprint / "RESULT.json"

        def copy_while_privileged(source_root: Path):
            portfolio = json.loads(portfolio_path.read_text())
            result = json.loads(result_path.read_text())
            original_portfolio = json.loads(json.dumps(portfolio))
            original_result = json.loads(json.dumps(result))
            portfolio["status"] = "closed"
            portfolio["projects"][0]["status"] = "complete"
            portfolio["block_refs"] = []
            result["status"] = "DONE"
            write_json(portfolio_path, portfolio)
            write_json(result_path, result)
            snapshot = original_copy(source_root)
            write_json(portfolio_path, original_portfolio)
            write_json(result_path, original_result)
            return snapshot

        with mock.patch.object(native, "_copy_native_tree", side_effect=copy_while_privileged):
            report, _runner = fixture.inspect()
        self.assertFalse(report.release_ready)
        self.assertTrue(any("native source changed after" in item for item in report.integrity_errors))


if __name__ == "__main__":
    unittest.main()
