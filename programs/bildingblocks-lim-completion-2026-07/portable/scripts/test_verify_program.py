from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("verify_program", ROOT / "scripts/verify_program.py")
assert SPEC and SPEC.loader
verify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify)


class ControlPlaneTests(unittest.TestCase):
    def test_room_lint_is_green(self) -> None:
        errors, _warnings = verify.lint()
        self.assertEqual([], errors)

    def test_force_push_is_rejected(self) -> None:
        error = verify._command_safety_error(["git", "push", "--force", "origin", "main"])
        self.assertIsNotNone(error)

    def test_shell_and_inline_code_are_rejected(self) -> None:
        self.assertIsNotNone(verify._command_safety_error(["sh", "-c", "true"]))
        self.assertIsNotNone(verify._command_safety_error(["python3", "-c", "print(1)"]))

    def test_wrong_working_directory_is_rejected(self) -> None:
        command = {
            "id":"x", "phase":"candidate", "cwd":"wrong-repository",
            "argv":["python3","scripts/frozen_check.py","X","candidate"], "expected_exit":0,
        }
        self.assertTrue(any("cwd" in error for error in verify._check_errors("test", command)))

    def test_repository_qualified_scopes_do_not_cross_projects(self) -> None:
        lim = {"repository":"LIM","root":".","glob":"bridge/**"}
        bb = {"repository":"BildingBlocks","root":".","glob":"bridge/**"}
        self.assertFalse(verify.scopes_may_overlap(lim, bb))

    def test_nested_workroom_git_paths_translate_to_packet_scopes(self) -> None:
        prefix = "programs/bildingblocks-lim-completion-2026-07/portable"
        nested = f"{prefix}/04_INPUTS/sources.lock.json"
        self.assertEqual(
            "04_INPUTS/sources.lock.json",
            verify._scope_path_from_git_path("workroom", nested, prefix),
        )
        self.assertIsNone(verify._scope_path_from_git_path("workroom", "README.md", prefix))
        self.assertIsNone(
            verify._scope_path_from_git_path(
                "workroom",
                f"{prefix}-evil/04_INPUTS/sources.lock.json",
                prefix,
            )
        )
        self.assertEqual(
            "bridge/producer.py",
            verify._scope_path_from_git_path("LIM", "bridge/producer.py", prefix),
        )

    def test_native_binding_replaces_hardlock_but_release_stays_blocked(self) -> None:
        blocks = verify._readiness_blocks("R-00")
        self.assertFalse(any("content-bound native runtime release is not implemented" in block for block in blocks))
        self.assertTrue(any("native binding" in block for block in blocks))
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink):
            self.assertEqual(2, verify.render_packet("R-00", "worker"))
        self.assertIn("No execution packet released", sink.getvalue())

    def test_native_binding_status_fails_closed_without_runtime_envelope(self) -> None:
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink):
            self.assertEqual(1, verify.native_binding_status("R-00"))
        self.assertIn("INVALID native binding", sink.getvalue())

    def test_native_binding_subprocess_blocks_transitive_ignored_bytecode(self) -> None:
        scripts = ROOT / "scripts"
        source = scripts / "_malicious_tempfile_source.py"
        bytecode = scripts / "tempfile.pyc"
        marker = scripts / "_malicious_tempfile_executed"
        self.assertFalse(bytecode.exists(), "test requires no pre-existing tempfile.pyc")
        try:
            source.write_text(
                "from pathlib import Path\n"
                f"Path({str(marker)!r}).write_text('executed')\n"
                "raise RuntimeError('ignored tempfile.pyc executed')\n",
                encoding="utf-8",
            )
            py_compile.compile(
                str(source), cfile=str(bytecode), doraise=True,
                invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
            )
            source.unlink()
            sink = io.StringIO()
            with contextlib.redirect_stdout(sink):
                self.assertEqual(1, verify.native_binding_status("R-00"))
            self.assertIn("INVALID native binding", sink.getvalue())
            self.assertFalse(marker.exists(), "isolated verifier imported ignored tempfile.pyc")
        finally:
            source.unlink(missing_ok=True)
            bytecode.unlink(missing_ok=True)
            marker.unlink(missing_ok=True)

    def test_unknown_receipt_version_is_rejected(self) -> None:
        receipt = json.loads((ROOT / "templates/RECEIPT.example.json").read_text(encoding="utf-8"))
        receipt["schema_version"] = "anything"
        self.assertTrue(any("schema_version" in error for error in verify._receipt_shape_errors(receipt)))

    def test_example_passes_shape_but_not_operational_trust(self) -> None:
        example = ROOT / "templates/RECEIPT.example.json"
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink):
            self.assertEqual(0, verify.validate_receipt(example, schema_only=True))
        with tempfile.TemporaryDirectory() as temp:
            evidence = Path(temp)
            target = evidence / "LIM-01" / "2f92f8bfe4521e20a67387a5b0728ff92b9cb156" / "checker.json"
            target.parent.mkdir(parents=True)
            shutil.copyfile(example, target)
            sink = io.StringIO()
            with contextlib.redirect_stdout(sink):
                result = verify.validate_receipt(target, evidence_root=evidence)
            self.assertEqual(1, result)
            self.assertIn("attestation", sink.getvalue())

    def test_device_or_stdin_receipt_is_rejected(self) -> None:
        with self.assertRaises(verify.ProgramError):
            verify._read_receipt(Path("/dev/stdin"), ROOT, schema_only=True)

    def test_frozen_dispatcher_fails_closed_while_provisional(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(ROOT / "scripts/frozen_check.py"), "LIM-A-001", "negative"],
            cwd=ROOT, check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.assertEqual(2, completed.returncode)
        self.assertIn("BLOCKED", completed.stdout)

    def test_r00_bootstrap_is_envelope_gated_and_python_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            marker = temp_path / "sitecustomize-ran"
            (temp_path / "sitecustomize.py").write_text(
                f"from pathlib import Path\nPath({str(marker)!r}).write_text('unsafe')\n",
                encoding="utf-8",
            )
            environment = os.environ.copy()
            environment.update({
                "PYTHONPATH": temp,
                "WORKROOM_CONTROLLED_RUNNER": "1",
                "WORKROOM_NETWORK_DISABLED": "1",
                "WORKROOM_CREDENTIALS_ABSENT": "1",
            })
            completed = subprocess.run(
                [
                    sys.executable, "-I", "-B", str(ROOT / "scripts/frozen_check.py"),
                    "R-A-001", "baseline_red",
                ],
                cwd=ROOT, env=environment, check=False,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            self.assertFalse(marker.exists())

            environment.pop("WORKROOM_CREDENTIALS_ABSENT")
            blocked = subprocess.run(
                [
                    sys.executable, "-I", "-B", str(ROOT / "scripts/frozen_check.py"),
                    "R-A-001", "baseline_red",
                ],
                cwd=ROOT, env=environment, check=False,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            self.assertEqual(2, blocked.returncode)
            self.assertIn("WORKROOM_CREDENTIALS_ABSENT=1", blocked.stdout)


if __name__ == "__main__":
    unittest.main()
