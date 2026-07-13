"""Tests for the judge adapter seam and its deterministic test fake."""

from __future__ import annotations

import unittest

from frontier_run.judge import (
    DeterministicFakeJudgeAdapter,
    JudgeAdapterError,
    JudgeRequest,
    JudgeVerdict,
    reject_if_doer,
)


def _request(**overrides) -> JudgeRequest:
    base = dict(
        room_id="example-project",
        sprint_id="build",
        candidate_commit="1" * 40,
        doer_model_id="frontier-coder-v1",
        declared_verifier_command="python -m unittest",
        verifier_outcome="passed",
        evidence_ref="OUTPUTS/verifier-report.json",
        evidence_digest="sha256:" + "a" * 64,
        mission="Build the thing",
        constraints="No new dependencies",
    )
    base.update(overrides)
    return JudgeRequest(**base)


class DoerRejectionTests(unittest.TestCase):
    def test_matching_model_id_is_rejected(self):
        adapter = DeterministicFakeJudgeAdapter(model_id="frontier-coder-v1")
        with self.assertRaises(JudgeAdapterError):
            reject_if_doer(adapter, "frontier-coder-v1")

    def test_distinct_model_id_is_accepted(self):
        adapter = DeterministicFakeJudgeAdapter(model_id="independent-judge-v1")
        reject_if_doer(adapter, "frontier-coder-v1")  # must not raise


class DeterministicFakeJudgeAdapterTests(unittest.TestCase):
    def test_returns_default_verdict(self):
        adapter = DeterministicFakeJudgeAdapter(model_id="independent-judge-v1", default_verdict="allow")
        verdict = adapter.judge(_request())
        self.assertEqual("allow", verdict.verdict)
        self.assertTrue(verdict.rationale.strip())

    def test_per_commit_override(self):
        commit = "2" * 40
        adapter = DeterministicFakeJudgeAdapter(
            model_id="independent-judge-v1",
            verdict_by_commit={commit: JudgeVerdict(verdict="block", rationale="Blocked for testing.")},
        )
        verdict = adapter.judge(_request(candidate_commit=commit))
        self.assertEqual("block", verdict.verdict)

    def test_deterministic_across_repeated_calls(self):
        adapter = DeterministicFakeJudgeAdapter(model_id="independent-judge-v1")
        request = _request()
        first = adapter.judge(request)
        second = adapter.judge(request)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
