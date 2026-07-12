#!/usr/bin/env python3
"""Self-check the run-cohort architecture package using only the stdlib."""

from __future__ import annotations

import itertools
import copy
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
SCHEMAS = ROOT / "schemas"
FIXTURES = ROOT / "fixtures"
TABLE = ROOT / "decision-table.json"
DRAFT = "https://json-schema.org/draft/2020-12/schema"
KNOWN_SCHEMA_KEYWORDS = {
    "$schema",
    "$id",
    "$ref",
    "$defs",
    "title",
    "type",
    "required",
    "properties",
    "additionalProperties",
    "const",
    "enum",
    "pattern",
    "minLength",
    "items",
    "minItems",
    "uniqueItems",
    "if",
    "then",
    "else",
}


class CheckFailure(AssertionError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailure(message)


def load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def json_type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    raise CheckFailure(f"unsupported JSON Schema type in harness: {expected}")


def resolve_ref(root: dict[str, Any], ref: str) -> Any:
    require(ref.startswith("#/"), f"only local JSON Pointer refs are permitted: {ref}")
    value: Any = root
    for raw_segment in ref[2:].split("/"):
        segment = raw_segment.replace("~1", "/").replace("~0", "~")
        require(isinstance(value, dict) and segment in value, f"unresolved ref: {ref}")
        value = value[segment]
    return value


def check_schema_shape(schema: Any, root: dict[str, Any], path: str = "$") -> None:
    """Validate the Draft 2020-12 keyword subset used by this package."""
    require(isinstance(schema, (dict, bool)), f"{path} must be a schema object or boolean")
    if isinstance(schema, bool):
        return
    unknown = set(schema) - KNOWN_SCHEMA_KEYWORDS
    require(not unknown, f"{path} uses unchecked or unknown keywords: {sorted(unknown)}")

    if "$ref" in schema:
        require(isinstance(schema["$ref"], str), f"{path}.$ref must be text")
        check_schema_shape(resolve_ref(root, schema["$ref"]), root, f"{path}.$ref")

    if "type" in schema:
        raw_types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        require(raw_types and all(isinstance(item, str) for item in raw_types), f"{path}.type invalid")
        for item in raw_types:
            json_type_matches(None if item == "null" else "", item)
    if "required" in schema:
        required = schema["required"]
        require(isinstance(required, list), f"{path}.required must be an array")
        require(all(isinstance(item, str) for item in required), f"{path}.required values must be strings")
        require(len(required) == len(set(required)), f"{path}.required contains duplicates")
    if "properties" in schema:
        require(isinstance(schema["properties"], dict), f"{path}.properties must be an object")
        for name, child in schema["properties"].items():
            check_schema_shape(child, root, f"{path}.properties.{name}")
    if "$defs" in schema:
        require(isinstance(schema["$defs"], dict), f"{path}.$defs must be an object")
        for name, child in schema["$defs"].items():
            check_schema_shape(child, root, f"{path}.$defs.{name}")
    if "items" in schema:
        check_schema_shape(schema["items"], root, f"{path}.items")
    if "additionalProperties" in schema:
        require(isinstance(schema["additionalProperties"], (dict, bool)), f"{path}.additionalProperties invalid")
        check_schema_shape(schema["additionalProperties"], root, f"{path}.additionalProperties")
    if "enum" in schema:
        require(isinstance(schema["enum"], list) and schema["enum"], f"{path}.enum must be non-empty")
        encoded = [json.dumps(item, sort_keys=True) for item in schema["enum"]]
        require(len(encoded) == len(set(encoded)), f"{path}.enum contains duplicates")
    if "pattern" in schema:
        require(isinstance(schema["pattern"], str), f"{path}.pattern must be text")
        re.compile(schema["pattern"])
    for keyword in ("minLength", "minItems"):
        if keyword in schema:
            value = schema[keyword]
            require(isinstance(value, int) and not isinstance(value, bool) and value >= 0, f"{path}.{keyword} invalid")
    if "uniqueItems" in schema:
        require(isinstance(schema["uniqueItems"], bool), f"{path}.uniqueItems must be boolean")
    if "if" in schema:
        require("then" in schema or "else" in schema, f"{path}.if needs then or else")
        check_schema_shape(schema["if"], root, f"{path}.if")
    if "then" in schema:
        check_schema_shape(schema["then"], root, f"{path}.then")
    if "else" in schema:
        check_schema_shape(schema["else"], root, f"{path}.else")


def validate(instance: Any, schema: Any, root: dict[str, Any], path: str = "$") -> list[str]:
    if schema is True:
        return []
    if schema is False:
        return [f"{path}: false schema"]
    if "$ref" in schema:
        return validate(instance, resolve_ref(root, schema["$ref"]), root, path)

    errors: list[str] = []
    if "type" in schema:
        expected = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(json_type_matches(instance, item) for item in expected):
            return [f"{path}: expected type {expected}"]
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: value is not in enum")
    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: string is shorter than minLength")
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            errors.append(f"{path}: string does not match pattern")
    if isinstance(instance, dict):
        required = schema.get("required", [])
        for name in required:
            if name not in instance:
                errors.append(f"{path}: missing required property {name}")
        properties = schema.get("properties", {})
        for name, value in instance.items():
            if name in properties:
                errors.extend(validate(value, properties[name], root, f"{path}.{name}"))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: additional property {name}")
            elif isinstance(schema.get("additionalProperties"), dict):
                errors.extend(validate(value, schema["additionalProperties"], root, f"{path}.{name}"))
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: array is shorter than minItems")
        if schema.get("uniqueItems"):
            encoded = [json.dumps(item, sort_keys=True) for item in instance]
            if len(encoded) != len(set(encoded)):
                errors.append(f"{path}: array items are not unique")
        if "items" in schema:
            for index, value in enumerate(instance):
                errors.extend(validate(value, schema["items"], root, f"{path}[{index}]"))
    if "if" in schema:
        condition_matches = not validate(instance, schema["if"], root, path)
        if condition_matches and "then" in schema:
            errors.extend(validate(instance, schema["then"], root, path))
        if not condition_matches and "else" in schema:
            errors.extend(validate(instance, schema["else"], root, path))
    return errors


def validate_graph(document: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for project_index, project in enumerate(document.get("projects", [])):
        nodes = project.get("sprints") if isinstance(project, dict) else None
        if nodes is None:
            continue
        ids = [node.get("sprint_id") for node in nodes]
        if len(ids) != len(set(ids)):
            errors.append(f"project[{project_index}]: duplicate sprint IDs")
        known = set(ids)
        if project.get("sprint_id") not in known:
            errors.append(f"project[{project_index}]: current sprint is not in graph")
        graph: dict[str, list[str]] = {}
        for node in nodes:
            node_id = node.get("sprint_id")
            dependencies = node.get("depends_on", [])
            graph[node_id] = dependencies
            if node_id in dependencies:
                errors.append(f"project[{project_index}]: self dependency at {node_id}")
            for dependency in dependencies:
                if dependency not in known:
                    errors.append(f"project[{project_index}]: unknown dependency {dependency}")

        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(node_id: str) -> None:
            if node_id in visiting:
                errors.append(f"project[{project_index}]: dependency cycle at {node_id}")
                return
            if node_id in visited:
                return
            visiting.add(node_id)
            for dependency in graph.get(node_id, []):
                if dependency in graph:
                    visit(dependency)
            visiting.remove(node_id)
            visited.add(node_id)

        for node_id in graph:
            visit(node_id)
    return errors


def validate_verdict_context(
    verdict: dict[str, Any],
    *,
    room_id: str,
    sprint_id: str,
    candidate_commit: str,
    doer_model_id: str,
    evidence_root: Path | None = None,
) -> list[str]:
    errors: list[str] = []
    if verdict.get("room_id") != room_id:
        errors.append("room binding mismatch")
    if verdict.get("sprint_id") != sprint_id:
        errors.append("sprint binding mismatch")
    if verdict.get("judged_commit") != candidate_commit:
        errors.append("candidate commit mismatch")
    if verdict.get("judge_model_id") == doer_model_id:
        errors.append("judge is not independent from doer")
    if not isinstance(verdict.get("judge_model_id"), str) or not verdict["judge_model_id"].strip():
        errors.append("judge model ID is blank")
    if not isinstance(verdict.get("rationale"), str) or not verdict["rationale"].strip():
        errors.append("rationale is blank")
    if evidence_root is not None:
        errors.extend(validate_evidence_ref(verdict.get("evidence_ref"), evidence_root))
    return errors


def validate_evidence_ref(reference: Any, evidence_root: Path) -> list[str]:
    if not isinstance(reference, dict):
        return ["evidence reference is not an object"]
    raw_path = reference.get("path")
    digest = reference.get("digest")
    if not isinstance(raw_path, str) or not re.fullmatch(r"OUTPUTS/[A-Za-z0-9][A-Za-z0-9._-]*", raw_path):
        return ["evidence path is not a normalized OUTPUTS basename"]
    requested = evidence_root / raw_path
    if requested.is_symlink() or not requested.is_file():
        return ["evidence is missing, a symlink, or not a regular file"]
    root = evidence_root.resolve()
    resolved = requested.resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        return ["evidence escapes its root"]
    actual = "sha256:" + hashlib.sha256(resolved.read_bytes()).hexdigest()
    if digest != actual:
        return ["evidence digest mismatch"]
    return []


def validate_candidate_context(
    candidate: dict[str, Any],
    *,
    room_id: str,
    sprint_id: str,
    evidence_root: Path,
) -> list[str]:
    errors: list[str] = []
    if candidate.get("room_id") != room_id:
        errors.append("candidate room binding mismatch")
    if candidate.get("sprint_id") != sprint_id:
        errors.append("candidate sprint binding mismatch")
    doer = candidate.get("doer_model_id")
    if not isinstance(doer, str) or not doer.strip():
        errors.append("candidate doer model ID is blank")
    if candidate.get("declared_verifier_command") != candidate.get("executed_verifier_command"):
        errors.append("candidate verifier command mismatch")
    if candidate.get("verifier_outcome") in {"passed", "failed"}:
        errors.extend(validate_evidence_ref(candidate.get("evidence_ref"), evidence_root))
    return errors


def current_verdict_errors(
    verdicts: list[dict[str, Any]], *, room_id: str, sprint_id: str, candidate_commit: str
) -> list[str]:
    matches = [
        item
        for item in verdicts
        if item.get("room_id") == room_id
        and item.get("sprint_id") == sprint_id
        and item.get("judged_commit") == candidate_commit
    ]
    if len(matches) > 1:
        return ["multiple verdicts bind the current candidate"]
    return []


def derive_verifier_gate(candidate: dict[str, Any], evidence_root: Path) -> str:
    if validate_candidate_context(
        candidate,
        room_id=str(candidate.get("room_id")),
        sprint_id=str(candidate.get("sprint_id")),
        evidence_root=evidence_root,
    ):
        return "unavailable"
    return {"passed": "green", "failed": "red", "unavailable": "unavailable"}[candidate["verifier_outcome"]]


def derive_continuation_ready(
    sprint_continuation: Any, result_continuation: Any, candidate: dict[str, Any]
) -> bool:
    if not isinstance(sprint_continuation, dict) or not isinstance(result_continuation, dict):
        return False
    seam = sprint_continuation.get("frozen_seam")
    command = sprint_continuation.get("verifier_command")
    return bool(
        result_continuation.get("required") is True
        and isinstance(seam, str)
        and seam.strip()
        and isinstance(command, str)
        and command.strip()
        and result_continuation.get("frozen_seam") == seam
        and result_continuation.get("verifier_command") == command
        and candidate.get("declared_verifier_command") == command
        and candidate.get("executed_verifier_command") == command
    )


def has_green_close_evidence(result: dict[str, Any]) -> bool:
    verification = result.get("verification")
    return bool(
        result.get("status") == "DONE"
        and isinstance(verification, list)
        and verification
        and all(isinstance(gate, dict) and gate.get("outcome") == "passed" for gate in verification)
        and any(
            gate.get("name") == "frontier-run close validation"
            and gate.get("outcome") == "passed"
            and gate.get("evidence_valid") is True
            for gate in verification
        )
    )


def derive_epic_cursor(
    nodes: list[dict[str, Any]], results: dict[str, dict[str, Any]]
) -> tuple[str, str | None]:
    sealed = {
        sprint_id
        for sprint_id, result in results.items()
        if result.get("status") in {"DONE", "PARTIAL"}
    }
    completed = {
        sprint_id
        for sprint_id, result in results.items()
        if has_green_close_evidence(result)
    }
    node_ids = {node["sprint_id"] for node in nodes}
    if node_ids.issubset(completed):
        return ("complete", None)
    actionable = [node for node in nodes if node["sprint_id"] not in sealed]
    for node in actionable:
        if set(node["depends_on"]).issubset(completed):
            return ("eligible", node["sprint_id"])
    return ("deadlocked", None)


def normalize_candidate_present(status: str, result: dict[str, Any]) -> bool:
    sealed = status == "CLOSED" and result.get("status") in {"DONE", "PARTIAL"}
    return bool(result.get("result_ref")) and not sealed


def matching_case(cases: list[dict[str, Any]], context: dict[str, Any]) -> dict[str, Any]:
    matches = [case for case in cases if all(context.get(key) == value for key, value in case["when"].items())]
    require(len(matches) == 1, f"expected exactly one rule case, found {len(matches)}")
    return matches[0]


def decide_reference(
    table: dict[str, Any],
    row: dict[str, Any],
    *,
    requested_action_is_reserved: bool = False,
    open_block: bool = False,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context = {
        "epic_cursor": "eligible",
        "verifier_binding": "available",
        "verifier_gate": "green",
        "continuation_ready": True,
        "input_error": False,
        "judge_binding": "valid",
        **(context or {}),
    }
    case: dict[str, Any]
    if requested_action_is_reserved:
        case = matching_case(table["rules"]["RESERVED_ACTION_RULE"], {"requested_action_is_reserved": True})
    elif open_block:
        case = matching_case(table["rules"]["OPEN_BLOCK_RULE"], {"open_block": True})
    elif context["input_error"]:
        case = matching_case(table["rules"]["INPUT_ERROR_RULE"], context)
    elif not row["reachable"]:
        case = matching_case(table["rules"][row["rule"]], context)
    elif row["verdict"] is not None and context["judge_binding"] in {"invalid", "ambiguous"}:
        case = matching_case(table["rules"]["JUDGE_BINDING_FAILURE_RULE"], context)
    else:
        case = matching_case(table["rules"][row["rule"]], context)

    decision = {
        "room_id": "example-project",
        "decision": case["decision"],
        "line": case["line"],
        "target_agent": case["target_agent"],
        "reason": case["reason"],
    }
    if case["decision"] in {"HALT", "UNREACHABLE"}:
        decision["halt_reason"] = case["halt_reason"]
    return decision


def check_rule_domains(table: dict[str, Any]) -> None:
    expected = {
        "READY_RULE": ("epic_cursor", {"eligible", "complete", "deadlocked"}),
        "CLOSED_RULE": ("epic_cursor", {"eligible", "complete", "deadlocked"}),
        "JUDGE_RULE": ("verifier_binding", {"available", "unavailable"}),
        "REVISION_RULE": ("continuation_ready", {True, False}),
        "JUDGE_BINDING_FAILURE_RULE": ("judge_binding", {"invalid", "ambiguous"}),
    }
    for rule, (key, values) in expected.items():
        cases = table["rules"][rule]
        actual = {case["when"].get(key) for case in cases}
        require(actual == values, f"{rule} does not cover {key}: {actual}")
        for value in values:
            matching_case(cases, {key: value})

    allow_cases = table["rules"]["ALLOW_RULE"]
    for gate in ("green", "unavailable"):
        for continuation_ready in (False, True):
            matching_case(allow_cases, {"verifier_gate": gate, "continuation_ready": continuation_ready})
    for continuation_ready in (False, True):
        matching_case(allow_cases, {"verifier_gate": "red", "continuation_ready": continuation_ready})


def validate_decision_shape(decision: dict[str, Any]) -> None:
    base_fields = {"room_id", "decision", "line", "target_agent", "reason"}
    allowed_decisions = {
        "ROUTE_ARCHITECT",
        "ROUTE_FRONTIER_CODER",
        "ROUTE_JUDGE",
        "ROUTE_CONTINUATION",
        "SEAL_RESULT",
        "HALT",
        "SKIP_ROOM",
        "ADVANCE_EPIC",
        "COMPLETE_EPIC",
        "UNREACHABLE",
    }
    expected_fields = base_fields | ({"halt_reason"} if decision.get("decision") in {"HALT", "UNREACHABLE"} else set())
    require(set(decision) == expected_fields, f"Decision has wrong fields: {decision}")
    require(decision["decision"] in allowed_decisions, f"undeclared Decision value: {decision['decision']}")
    require(isinstance(decision["room_id"], str) and decision["room_id"], "Decision room_id is blank")
    require(isinstance(decision["reason"], str) and decision["reason"].strip(), "Decision reason is blank")
    if decision["decision"].startswith("ROUTE_"):
        require(decision["line"] in {"premium", "continuation"}, "agent route lacks valid line")
        require(decision["target_agent"] is not None, "agent route lacks target")
    else:
        require(decision["line"] is None and decision["target_agent"] is None, "control decision has an agent route")
    if "halt_reason" in decision:
        require(isinstance(decision["halt_reason"], str) and decision["halt_reason"].strip(), "halt reason is blank")


def check_decision_table(table: dict[str, Any]) -> None:
    statuses = table["dimensions"]["status"]
    candidates = table["dimensions"]["candidate_present"]
    verdicts = table["dimensions"]["verdict"]
    expected_keys = set(itertools.product(statuses, candidates, verdicts))
    rows = table["rows"]
    actual_keys = [(row["status"], row["candidate_present"], row["verdict"]) for row in rows]
    require(len(rows) == 30, f"decision table must have 30 rows, found {len(rows)}")
    require(len(actual_keys) == len(set(actual_keys)), "decision table has duplicate cells")
    require(set(actual_keys) == expected_keys, "decision table has uncovered or extra cells")
    require(all(row["rule"] in table["rules"] for row in rows), "a decision row references an unknown rule")
    expected_precedence = [
        "reserved_action",
        "open_auth_block",
        "normalized_input_error",
        "lifecycle_reachability",
        "judge_binding",
        "green_evidence",
        "continuation_eligibility",
        "epic_cursor",
    ]
    require(table["precedence"] == expected_precedence, "decision precedence stages are missing or reordered")

    expected_default = {
        "READY_RULE": "ROUTE_ARCHITECT",
        "BUILD_RULE": "ROUTE_FRONTIER_CODER",
        "JUDGE_RULE": "ROUTE_JUDGE",
        "ALLOW_RULE": "SEAL_RESULT",
        "HALT_JUDGE_BLOCK": "HALT",
        "REVISION_RULE": "ROUTE_CONTINUATION",
        "HALT_JUDGE_ESCALATE": "HALT",
        "CLOSED_RULE": "ADVANCE_EPIC",
        "U_VERDICT_WITHOUT_CANDIDATE": "UNREACHABLE",
        "U_CANDIDATE_REQUIRES_ACTIVE": "UNREACHABLE",
    }
    for row in rows:
        resolved = decide_reference(table, row)
        validate_decision_shape(resolved)
        require(resolved["decision"] == expected_default[row["rule"]], f"wrong default decision for cell: {row}")

    unreachable = [row for row in rows if not row["reachable"]]
    require(len(unreachable) == 22, f"expected 22 explicit unreachable cells, found {len(unreachable)}")
    for row in unreachable:
        case = matching_case(table["rules"][row["rule"]], {})
        require(case["decision"] == "UNREACHABLE", "unreachable cell does not resolve to UNREACHABLE")
        require(bool(case.get("halt_reason")), "unreachable cell lacks explicit reason")

    check_rule_domains(table)

    refinement_contexts: dict[str, list[dict[str, Any]]] = {
        "READY_RULE": [
            {"epic_cursor": "eligible"},
            {"epic_cursor": "complete"},
            {"epic_cursor": "deadlocked"},
        ],
        "CLOSED_RULE": [
            {"epic_cursor": "eligible"},
            {"epic_cursor": "complete"},
            {"epic_cursor": "deadlocked"},
        ],
        "JUDGE_RULE": [{"verifier_binding": value} for value in ("available", "unavailable")],
        "ALLOW_RULE": [
            {"verifier_gate": "green"},
            {"verifier_gate": "unavailable"},
            {"verifier_gate": "red", "continuation_ready": True},
            {"verifier_gate": "red", "continuation_ready": False},
        ],
        "REVISION_RULE": [{"continuation_ready": value} for value in (True, False)],
    }
    for row in (item for item in rows if item["reachable"]):
        for context in refinement_contexts.get(row["rule"], [{}]):
            validate_decision_shape(decide_reference(table, row, context=context))

    # The dominance proof is executable over every lifecycle cell.
    for row in rows:
        reserved = decide_reference(table, row, requested_action_is_reserved=True, open_block=True)
        validate_decision_shape(reserved)
        require(reserved["decision"] == "HALT" and reserved["reason"] == "reserved_action", "reserved action lost precedence")
        blocked = decide_reference(table, row, open_block=True)
        validate_decision_shape(blocked)
        require(blocked["decision"] == "SKIP_ROOM" and blocked["reason"] == "open_auth_block", "open block lost precedence")

    active_allow = next(row for row in rows if row["rule"] == "ALLOW_RULE")
    require(decide_reference(table, active_allow, context={"input_error": True})["reason"] == "normalized_input_error", "input error did not halt")
    require(decide_reference(table, active_allow, context={"judge_binding": "invalid"})["reason"] == "judge_binding_invalid", "invalid verdict binding did not halt")
    require(decide_reference(table, active_allow, context={"judge_binding": "ambiguous"})["reason"] == "judge_binding_ambiguous", "ambiguous verdict binding did not halt")

    # Evidence and continuation refinements are explicit and fail closed.
    allow_row = next(row for row in rows if row["rule"] == "ALLOW_RULE")
    require(decide_reference(table, allow_row, context={"verifier_gate": "green"})["decision"] == "SEAL_RESULT", "green allow does not seal")
    require(decide_reference(table, allow_row, context={"verifier_gate": "unavailable"})["decision"] == "HALT", "unavailable verifier does not halt")
    require(decide_reference(table, allow_row, context={"verifier_gate": "red", "continuation_ready": True})["decision"] == "ROUTE_CONTINUATION", "red allow does not revise")
    require(decide_reference(table, allow_row, context={"verifier_gate": "red", "continuation_ready": False})["decision"] == "ROUTE_FRONTIER_CODER", "unsafe continuation does not fall back to premium")

    all_cases = [case for cases in table["rules"].values() for case in cases]
    for case in all_cases:
        decision = case["decision"]
        line = case["line"]
        target = case["target_agent"]
        if decision.startswith("ROUTE_"):
            require(line in {"premium", "continuation"}, f"route {decision} lacks a routing line")
            require(target is not None, f"route {decision} lacks a target")
        else:
            require(line is None and target is None, f"control decision {decision} is mislabeled as agent work")
        if line == "continuation":
            require(case["when"].get("continuation_ready") is True, "continuation lacks exact precondition guard")


def main() -> int:
    checks: list[str] = []

    portfolio_schema = load_json(SCHEMAS / "portfolio-run-v1-with-sprint-dependencies.schema.json")
    verdict_schema = load_json(SCHEMAS / "judge-verdict.schema.json")
    candidate_schema = load_json(SCHEMAS / "candidate-provenance.schema.json")
    schemas = (
        ("portfolio schema", portfolio_schema),
        ("judge verdict schema", verdict_schema),
        ("candidate provenance schema", candidate_schema),
    )
    for name, schema in schemas:
        require(schema.get("$schema") == DRAFT, f"{name} does not declare Draft 2020-12")
        check_schema_shape(schema, schema)
        checks.append(f"{name} parses and passes the strict checked Draft 2020-12 keyword subset")

    legacy = load_json(FIXTURES / "portfolio-v1-legacy-valid.json")
    graph_valid = load_json(FIXTURES / "portfolio-graph-valid.json")
    graph_structural_invalid = load_json(FIXTURES / "portfolio-graph-structural-invalid.json")
    graph_cycle_invalid = load_json(FIXTURES / "portfolio-graph-cycle-invalid.json")
    require(not validate(legacy, portfolio_schema, portfolio_schema), "legacy no-extension portfolio was rejected")
    require(not validate_graph(legacy), "legacy no-extension portfolio failed graph semantics")
    require(not validate(graph_valid, portfolio_schema, portfolio_schema), "valid graph fixture was rejected")
    require(not validate_graph(graph_valid), "valid graph fixture failed graph semantics")
    require(bool(validate(graph_structural_invalid, portfolio_schema, portfolio_schema)), "structurally invalid graph fixture was accepted")
    require(not validate(graph_cycle_invalid, portfolio_schema, portfolio_schema), "cycle fixture should be structurally schema-valid")
    require(bool(validate_graph(graph_cycle_invalid)), "cycle fixture was not rejected semantically")

    graph_mutations: list[tuple[str, dict[str, Any], str]] = []
    duplicate_ids = copy.deepcopy(graph_valid)
    duplicate_ids["projects"][0]["sprints"][2]["sprint_id"] = "build"
    graph_mutations.append(("duplicate sprint IDs", duplicate_ids, "semantic"))
    duplicate_edges = copy.deepcopy(graph_valid)
    duplicate_edges["projects"][0]["sprints"][2]["depends_on"] = ["build", "build"]
    graph_mutations.append(("duplicate edges", duplicate_edges, "schema"))
    unknown_dependency = copy.deepcopy(graph_valid)
    unknown_dependency["projects"][0]["sprints"][2]["depends_on"] = ["other-room-sprint"]
    graph_mutations.append(("unknown dependency", unknown_dependency, "semantic"))
    self_edge = copy.deepcopy(graph_valid)
    self_edge["projects"][0]["sprints"][1]["depends_on"] = ["build"]
    graph_mutations.append(("self edge", self_edge, "semantic"))
    missing_current = copy.deepcopy(graph_valid)
    missing_current["projects"][0]["sprint_id"] = "missing"
    graph_mutations.append(("current sprint outside graph", missing_current, "semantic"))
    empty_graph = copy.deepcopy(graph_valid)
    empty_graph["projects"][0]["sprints"] = []
    graph_mutations.append(("empty graph", empty_graph, "schema"))
    for label, document, layer in graph_mutations:
        errors = validate(document, portfolio_schema, portfolio_schema) if layer == "schema" else validate_graph(document)
        require(bool(errors), f"{label} was not rejected at the {layer} layer")

    nodes = graph_valid["projects"][0]["sprints"] + [{"sprint_id": "lint", "depends_on": ["architecture"]}]
    green_close = {
        "status": "DONE",
        "verification": [
            {
                "name": "frontier-run close validation",
                "outcome": "passed",
                "evidence_valid": True,
            }
        ],
    }
    require(derive_epic_cursor(nodes, {}) == ("eligible", "architecture"), "root selection is not deterministic")
    require(
        derive_epic_cursor(nodes, {"architecture": green_close})
        == ("eligible", "build"),
        "simultaneously eligible nodes did not resolve by array order",
    )
    require(
        derive_epic_cursor(
            nodes,
            {"architecture": {**green_close, "status": "PARTIAL"}},
        )
        == ("deadlocked", None),
        "PARTIAL incorrectly satisfied a dependency",
    )
    require(
        derive_epic_cursor(
            nodes,
            {
                "architecture": {
                    "status": "DONE",
                    "verification": [
                        {"name": "product gate", "outcome": "passed", "evidence_valid": True}
                    ],
                }
            },
        )
        == ("deadlocked", None),
        "DONE without a green close gate incorrectly satisfied a dependency",
    )
    one_node = [{"sprint_id": "only", "depends_on": []}]
    require(
        derive_epic_cursor(one_node, {"only": {**green_close, "status": "PARTIAL"}})
        == ("deadlocked", None),
        "one-node PARTIAL epic was incorrectly completed",
    )
    require(
        derive_epic_cursor(
            one_node,
            {
                "only": {
                    "status": "DONE",
                    "verification": [
                        {"name": "product gate", "outcome": "passed", "evidence_valid": True}
                    ],
                }
            },
        )
        == ("deadlocked", None),
        "one-node unverified DONE epic was incorrectly completed",
    )
    require(
        derive_epic_cursor(one_node, {"unrelated": green_close}) == ("eligible", "only"),
        "unrelated historical result incorrectly completed the graph",
    )
    checks.append("portfolio fixtures and every declared graph invariant pass, including deterministic ties and legacy no-extension")

    verdict_valid = load_json(FIXTURES / "judge-verdict-valid.json")
    verdict_structural_invalid = load_json(FIXTURES / "judge-verdict-structural-invalid.json")
    verdict_semantic_invalid = load_json(FIXTURES / "judge-verdict-semantic-invalid.json")
    require(not validate(verdict_valid, verdict_schema, verdict_schema), "valid judge verdict was rejected")
    require(bool(validate(verdict_structural_invalid, verdict_schema, verdict_schema)), "structurally invalid verdict was accepted")
    require(not validate(verdict_semantic_invalid, verdict_schema, verdict_schema), "semantic-invalid verdict should pass schema")
    candidate_valid = load_json(FIXTURES / "candidate-provenance-valid.json")
    candidate_structural_invalid = load_json(FIXTURES / "candidate-provenance-structural-invalid.json")
    require(not validate(candidate_valid, candidate_schema, candidate_schema), "valid candidate provenance was rejected")
    require(bool(validate(candidate_structural_invalid, candidate_schema, candidate_schema)), "invalid candidate provenance was accepted")

    def require_schema_invalid_mutation(
        label: str, document: dict[str, Any], schema: dict[str, Any]
    ) -> None:
        require(bool(validate(document, schema, schema)), f"focused structural mutation was accepted: {label}")

    for required_field in verdict_schema["required"]:
        mutated = copy.deepcopy(verdict_valid)
        mutated.pop(required_field)
        require_schema_invalid_mutation(f"missing verdict {required_field}", mutated, verdict_schema)
    verdict_mutations = {
        "bad verdict enum": ("verdict", "approve"),
        "mutable judged commit": ("judged_commit", "main"),
        "blank judge model": ("judge_model_id", " "),
        "blank rationale": ("rationale", " "),
    }
    for label, (field, value) in verdict_mutations.items():
        mutated = copy.deepcopy(verdict_valid)
        mutated[field] = value
        require_schema_invalid_mutation(label, mutated, verdict_schema)
    for unsafe_path in ("OUTPUTS/..", "OUTPUTS/../secret", "OUTPUTS/x\\secret", "OUTPUTS/x\n"):
        mutated = copy.deepcopy(verdict_valid)
        mutated["evidence_ref"]["path"] = unsafe_path
        require_schema_invalid_mutation(f"unsafe evidence path {unsafe_path!r}", mutated, verdict_schema)

    context = {
        "room_id": "example-project",
        "sprint_id": "build",
        "candidate_commit": "1" * 40,
        "doer_model_id": "frontier-coder-v1",
        "evidence_root": FIXTURES,
    }
    require(not validate_verdict_context(verdict_valid, **context), "valid verdict failed contextual binding")
    require(bool(validate_verdict_context(verdict_semantic_invalid, **context)), "non-independent judge was accepted")
    for field, wrong in (("room_id", "other-room"), ("sprint_id", "other-sprint"), ("judged_commit", "2" * 40)):
        mutated = copy.deepcopy(verdict_valid)
        mutated[field] = wrong
        require(bool(validate_verdict_context(mutated, **context)), f"verdict {field} mismatch was accepted")
    missing_evidence = copy.deepcopy(verdict_valid)
    missing_evidence["evidence_ref"]["path"] = "OUTPUTS/missing.json"
    require(bool(validate_verdict_context(missing_evidence, **context)), "missing verdict evidence was accepted")
    tampered_evidence = copy.deepcopy(verdict_valid)
    tampered_evidence["evidence_ref"]["digest"] = "sha256:" + "a" * 64
    require(bool(validate_verdict_context(tampered_evidence, **context)), "tampered verdict evidence was accepted")
    require(
        bool(current_verdict_errors([verdict_valid, copy.deepcopy(verdict_valid)], room_id="example-project", sprint_id="build", candidate_commit="1" * 40)),
        "duplicate current verdicts were accepted",
    )
    require(set(verdict_schema["properties"]["verdict"]["enum"]) == {"allow", "block", "revise", "escalate"}, "judge verdict enum is not exact")

    require(
        not validate_candidate_context(candidate_valid, room_id="example-project", sprint_id="build", evidence_root=FIXTURES),
        "valid candidate provenance failed contextual validation",
    )
    require(derive_verifier_gate(candidate_valid, FIXTURES) == "green", "passed candidate evidence is not green")
    failed_candidate = copy.deepcopy(candidate_valid)
    failed_candidate["verifier_outcome"] = "failed"
    require(derive_verifier_gate(failed_candidate, FIXTURES) == "red", "failed candidate evidence is not red")
    mismatched_command = copy.deepcopy(candidate_valid)
    mismatched_command["executed_verifier_command"] = "python -m other"
    require(derive_verifier_gate(mismatched_command, FIXTURES) == "unavailable", "command mismatch did not fail closed")
    tampered_candidate = copy.deepcopy(candidate_valid)
    tampered_candidate["evidence_ref"]["digest"] = "sha256:" + "b" * 64
    require(derive_verifier_gate(tampered_candidate, FIXTURES) == "unavailable", "candidate digest mismatch did not fail closed")
    sprint_cont = {"frozen_seam": "package.module:callable", "verifier_command": "python -m unittest"}
    result_cont = {"required": True, **sprint_cont}
    require(derive_continuation_ready(sprint_cont, result_cont, candidate_valid), "valid continuation contract was rejected")
    require(
        not derive_continuation_ready(sprint_cont, result_cont, mismatched_command),
        "executed verifier mismatch allowed continuation",
    )
    mismatched_result_cont = {"required": True, "frozen_seam": "other", "verifier_command": "python -m unittest"}
    require(not derive_continuation_ready(sprint_cont, mismatched_result_cont, candidate_valid), "seam mismatch allowed continuation")
    require(not derive_continuation_ready(sprint_cont, {**result_cont, "required": False}, candidate_valid), "required=false allowed continuation")
    checks.append("candidate and judge artifacts pass structural, binding, independence, safe-path, digest, and uniqueness checks")

    decision_table = load_json(TABLE)
    check_decision_table(decision_table)
    require(
        normalize_candidate_present(
            "CLOSED", {"status": "DONE", "result_ref": "1" * 40}
        )
        is False,
        "sealed CLOSED result was normalized as a current candidate",
    )
    require(
        normalize_candidate_present(
            "ACTIVE", {"status": "NOT_STARTED", "result_ref": "1" * 40}
        )
        is True,
        "ACTIVE retained candidate disappeared during normalization",
    )
    checks.append("decision table covers 30 cells, exact Decision shape, all refinements, fail-closed recovery, and dominance")

    # Build and route a real current v1 room. This also proves state.json.status is
    # authoritative when immutable sprint framing still says READY.
    sys.path.insert(0, str(ROOT.parents[1]))
    from frontier_run.contracts import init_room, init_sprint, validate_room

    with tempfile.TemporaryDirectory() as tempdir:
        temp_root = Path(tempdir)
        project = temp_root / "project"
        project.mkdir()
        room = init_room(
            project,
            project_name="Legacy Project",
            repository="https://github.com/example/legacy",
            project_ref="a" * 40,
            canonical_path=str(project),
            governance_ref="b" * 40,
        )
        require(not validate_room(room), "generated v1 READY room did not validate")
        ready_row = next(
            row
            for row in decision_table["rows"]
            if (row["status"], row["candidate_present"], row["verdict"]) == ("READY", False, None)
        )
        require(decide_reference(decision_table, ready_row)["decision"] == "ROUTE_ARCHITECT", "legacy READY room did not route")
        sprint_dir = init_sprint(
            room,
            sprint_id="legacy-sprint",
            objective="Exercise unchanged v1 routing",
            success_criterion="The generated v1 room validates and routes",
            isolation_mode="git_worktree",
            work_path=str(temp_root / "worktrees" / "legacy-sprint"),
            branch="frontier/legacy-sprint",
        )
        require(not validate_room(room), "generated v1 ACTIVE room did not validate")
        state = load_json(room / "state.json")
        sprint = load_json(sprint_dir / "sprint.json")
        require(state["status"] == "ACTIVE" and sprint["status"] == "READY", "status-authority fixture lost its mismatch")
        active_row = next(
            row
            for row in decision_table["rows"]
            if (row["status"], row["candidate_present"], row["verdict"]) == (state["status"], False, None)
        )
        require(decide_reference(decision_table, active_row)["decision"] == "ROUTE_FRONTIER_CODER", "legacy ACTIVE room did not route from state.json.status")
    checks.append("an actual no-extension v1 room validates and routes READY/ACTIVE from authoritative state.json")

    for item in checks:
        print(f"PASS: {item}")
    print(f"PASS: {len(checks)} architecture gate groups completed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (CheckFailure, OSError, json.JSONDecodeError, re.error) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
