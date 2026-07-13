"""Tests for the optional projects[].sprints portfolio dependency extension."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from frontier_run.cohort import derive_epic_cursor, validate_sprint_graph
from frontier_run.contracts import _read_json, _write_json, init_room, init_sprint
from frontier_run.portfolio import add_room, init_portfolio_run, validate_portfolio_run


SHA_A = "a" * 40
SHA_B = "b" * 40

VALID_GRAPH = [
    {"sprint_id": "architecture", "depends_on": []},
    {"sprint_id": "build", "depends_on": ["architecture"]},
    {"sprint_id": "integration", "depends_on": ["build"]},
]


class PortfolioGraphTests(unittest.TestCase):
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
        init_sprint(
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

    def _set_graph(self, sprints) -> dict:
        run_path = self.run_dir / "portfolio-run.json"
        document = _read_json(run_path)
        document["projects"][0]["sprints"] = sprints
        _write_json(run_path, document)
        return document

    # -- legacy compatibility -------------------------------------------------

    def test_legacy_project_without_sprints_still_validates(self):
        self.assertEqual([], validate_portfolio_run(self.run_dir))

    def test_legacy_project_active_sprint_mismatch_is_still_rejected(self):
        state_path = self.room / "state.json"
        state = _read_json(state_path)
        state["active_sprint"] = None
        state["status"] = "READY"
        _write_json(state_path, state)
        errors = validate_portfolio_run(self.run_dir)
        self.assertTrue(any("active sprint differs" in error for error in errors))

    # -- structural / semantic graph validation --------------------------------

    def test_valid_graph_validates(self):
        self._set_graph(copy.deepcopy(VALID_GRAPH))
        self.assertEqual([], validate_portfolio_run(self.run_dir))

    def test_duplicate_sprint_ids_rejected(self):
        graph = copy.deepcopy(VALID_GRAPH)
        graph[2]["sprint_id"] = "build"
        self._set_graph(graph)
        errors = validate_sprint_graph({"sprint_id": "build", "sprints": graph})
        self.assertTrue(any("duplicate sprint IDs" in error for error in errors))

    def test_duplicate_dependency_edges_rejected(self):
        graph = copy.deepcopy(VALID_GRAPH)
        graph[2]["depends_on"] = ["build", "build"]
        errors = validate_sprint_graph({"sprint_id": "build", "sprints": graph})
        self.assertTrue(any("duplicate dependency edges" in error for error in errors))

    def test_unknown_dependency_rejected(self):
        graph = copy.deepcopy(VALID_GRAPH)
        graph[2]["depends_on"] = ["other-room-sprint"]
        errors = validate_sprint_graph({"sprint_id": "build", "sprints": graph})
        self.assertTrue(any("unknown sprint" in error for error in errors))

    def test_self_dependency_rejected(self):
        graph = copy.deepcopy(VALID_GRAPH)
        graph[1]["depends_on"] = ["build"]
        errors = validate_sprint_graph({"sprint_id": "build", "sprints": graph})
        self.assertTrue(any("depends on itself" in error for error in errors))

    def test_current_sprint_outside_graph_rejected(self):
        graph = copy.deepcopy(VALID_GRAPH)
        errors = validate_sprint_graph({"sprint_id": "missing", "sprints": graph})
        self.assertTrue(any("not a member of its own dependency graph" in error for error in errors))

    def test_empty_graph_rejected(self):
        errors = validate_sprint_graph({"sprint_id": "build", "sprints": []})
        self.assertTrue(any("non-empty" in error for error in errors))

    def test_cycle_rejected(self):
        graph = [
            {"sprint_id": "architecture", "depends_on": ["build"]},
            {"sprint_id": "build", "depends_on": ["architecture"]},
        ]
        errors = validate_sprint_graph({"sprint_id": "architecture", "sprints": graph})
        self.assertTrue(any("cycle" in error for error in errors))

    def test_project_without_sprints_key_has_no_graph_errors(self):
        self.assertEqual([], validate_sprint_graph({"sprint_id": "build"}))

    # -- READY transition compatibility ----------------------------------------

    def test_ready_graph_tick_allows_null_active_sprint(self):
        self._set_graph(copy.deepcopy(VALID_GRAPH))
        run_path = self.run_dir / "portfolio-run.json"
        document = _read_json(run_path)
        document["projects"][0]["sprint_id"] = "architecture"
        _write_json(run_path, document)

        state_path = self.room / "state.json"
        state = _read_json(state_path)
        state["active_sprint"] = None
        state["status"] = "READY"
        _write_json(state_path, state)

        errors = validate_portfolio_run(self.run_dir)
        self.assertFalse(any("active sprint differs" in error for error in errors))

    def test_active_graph_project_still_requires_matching_active_sprint(self):
        self._set_graph(copy.deepcopy(VALID_GRAPH))
        run_path = self.run_dir / "portfolio-run.json"
        document = _read_json(run_path)
        document["projects"][0]["sprint_id"] = "architecture"
        _write_json(run_path, document)
        # state.active_sprint is still "build" (from setUp) and status ACTIVE.
        errors = validate_portfolio_run(self.run_dir)
        self.assertTrue(any("active sprint differs" in error for error in errors))


class EpicCursorTieBreakTests(unittest.TestCase):
    def test_root_selection_is_deterministic(self):
        nodes = VALID_GRAPH + [{"sprint_id": "lint", "depends_on": ["architecture"]}]
        self.assertEqual(("eligible", "architecture"), derive_epic_cursor(nodes, {}))

    def test_simultaneously_eligible_nodes_resolve_by_array_order(self):
        nodes = VALID_GRAPH + [{"sprint_id": "lint", "depends_on": ["architecture"]}]
        green_close = {
            "status": "DONE",
            "verification": [{"name": "frontier-run close validation", "outcome": "passed", "evidence_valid": True}],
        }
        self.assertEqual(("eligible", "build"), derive_epic_cursor(nodes, {"architecture": green_close}))

    def test_partial_does_not_satisfy_a_dependency(self):
        nodes = VALID_GRAPH
        green_close = {
            "status": "PARTIAL",
            "verification": [{"name": "frontier-run close validation", "outcome": "passed", "evidence_valid": True}],
        }
        self.assertEqual(("deadlocked", None), derive_epic_cursor(nodes, {"architecture": green_close}))

    def test_done_without_green_close_gate_does_not_satisfy_a_dependency(self):
        nodes = VALID_GRAPH
        result = {
            "status": "DONE",
            "verification": [{"name": "product gate", "outcome": "passed", "evidence_valid": True}],
        }
        self.assertEqual(("deadlocked", None), derive_epic_cursor(nodes, {"architecture": result}))

    def test_unrelated_historical_result_does_not_complete_the_graph(self):
        nodes = [{"sprint_id": "only", "depends_on": []}]
        green_close = {
            "status": "DONE",
            "verification": [{"name": "frontier-run close validation", "outcome": "passed", "evidence_valid": True}],
        }
        self.assertEqual(("eligible", "only"), derive_epic_cursor(nodes, {"unrelated": green_close}))

    def test_graph_complete_when_every_node_has_green_close_evidence(self):
        nodes = [{"sprint_id": "only", "depends_on": []}]
        green_close = {
            "status": "DONE",
            "verification": [{"name": "frontier-run close validation", "outcome": "passed", "evidence_valid": True}],
        }
        self.assertEqual(("complete", None), derive_epic_cursor(nodes, {"only": green_close}))


if __name__ == "__main__":
    unittest.main()
