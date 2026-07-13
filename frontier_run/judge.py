"""Judge adapter seam: an interface plus a deterministic test fake.

Design authority: design/run-cohort/ARCHITECTURE.md section 8. This module
does not select or implement a real judge model — that remains reserved to a
human per this sprint's CONSTRAINTS.md. It only defines the seam the
executor calls through and a deterministic fake usable in tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Optional, Protocol


class JudgeAdapterError(ValueError):
    """Raised when an adapter is misconfigured, e.g. sharing the doer's
    model ID (judge independence would be violated)."""


@dataclass(frozen=True)
class JudgeRequest:
    room_id: str
    sprint_id: str
    candidate_commit: str
    doer_model_id: str
    declared_verifier_command: str
    verifier_outcome: str  # "passed" | "failed" | "unavailable"
    evidence_ref: Optional[str]
    evidence_digest: Optional[str]
    mission: str
    constraints: str
    artifact_digests: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class JudgeVerdict:
    verdict: str  # "allow" | "block" | "revise" | "escalate"
    rationale: str


class JudgeAdapter(Protocol):
    model_id: str

    def judge(self, request: JudgeRequest) -> JudgeVerdict:
        """Return one schema-valid verdict for request.candidate_commit."""
        ...


def reject_if_doer(adapter: JudgeAdapter, doer_model_id: str) -> None:
    """The executor calls this before invoking an adapter. Raises if the
    adapter shares the doer's model ID, so judge independence can never be
    silently violated by misconfiguration."""
    if adapter.model_id == doer_model_id:
        raise JudgeAdapterError(
            f"judge adapter model_id {adapter.model_id!r} must differ from the doer model_id {doer_model_id!r}"
        )


@dataclass(frozen=True)
class DeterministicFakeJudgeAdapter:
    """A test double: no model calls, no randomness. Returns a fixed verdict
    for every request, or a per-candidate-commit override, so tests can
    exercise the executor's routing without a real judge model."""

    model_id: str
    default_verdict: str = "allow"
    default_rationale: str = "Deterministic fake judge: default verdict for testing."
    verdict_by_commit: Mapping[str, JudgeVerdict] = field(default_factory=dict)

    def judge(self, request: JudgeRequest) -> JudgeVerdict:
        if request.candidate_commit in self.verdict_by_commit:
            return self.verdict_by_commit[request.candidate_commit]
        return JudgeVerdict(verdict=self.default_verdict, rationale=self.default_rationale)


# Named, explicitly test-only adapters the CLI's --judge-adapter flag can
# select. Selecting or implementing a real judge model remains reserved to a
# human; these names are prefixed to make that unmistakable, not a menu of
# production choices.
_FAKE_ADAPTER_VERDICTS = ("allow", "block", "revise", "escalate")


def resolve_judge_adapter(name: Optional[str]) -> Optional[JudgeAdapter]:
    """Resolve a --judge-adapter NAME to an adapter, or None (unconfigured).
    Only deterministic-fake-<verdict> names are recognized in this sprint."""
    if name is None:
        return None
    prefix = "deterministic-fake-"
    if name.startswith(prefix) and name[len(prefix):] in _FAKE_ADAPTER_VERDICTS:
        verdict = name[len(prefix):]
        return DeterministicFakeJudgeAdapter(
            model_id="deterministic-fake-judge-v1",
            default_verdict=verdict,
            default_rationale=f"Deterministic fake judge ({name}): fixed {verdict} for every candidate.",
        )
    raise JudgeAdapterError(
        f"unknown judge adapter {name!r}; expected one of "
        + ", ".join(f"deterministic-fake-{verdict}" for verdict in _FAKE_ADAPTER_VERDICTS)
    )
