from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .cohort_executor import ExecutorError, run_cohort
from .contracts import (
    ContractError,
    attach_output,
    discover_governance_ref,
    init_room,
    init_sprint,
    validate_room,
)
from .judge import JudgeAdapterError, resolve_judge_adapter
from .portfolio import add_room, init_portfolio_run, validate_portfolio_run


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="frontier-run")
    subparsers = parser.add_subparsers(dest="command", required=True)

    room = subparsers.add_parser("init-room", help="create a versioned project room")
    room.add_argument("project_dir", type=Path)
    room.add_argument("--project-name", required=True)
    room.add_argument("--repository", required=True)
    room.add_argument("--project-ref", required=True)
    room.add_argument("--canonical-path", required=True)
    room.add_argument("--governance-ref")
    room.add_argument(
        "--governance-repository",
        default="https://github.com/CryptosourusTex/Frontier-Run",
    )
    room.add_argument("--regime", default="engineering")

    sprint = subparsers.add_parser("init-sprint", help="create an isolated sprint contract")
    sprint.add_argument("room", type=Path)
    sprint.add_argument("--sprint-id", required=True)
    sprint.add_argument("--objective", required=True)
    sprint.add_argument("--success-criterion", required=True)
    sprint.add_argument("--isolation-mode", choices=("git_worktree", "sandbox"), required=True)
    sprint.add_argument("--work-path", required=True)
    sprint.add_argument("--branch", required=True)

    validate = subparsers.add_parser("validate", help="validate a room and active sprint")
    validate.add_argument("room", type=Path)
    validate.add_argument("--close", action="store_true")

    output = subparsers.add_parser("attach-output", help="copy and hash an active sprint output")
    output.add_argument("room", type=Path)
    output.add_argument("artifact", type=Path)
    output.add_argument("--kind", required=True)
    output.add_argument("--name")
    output.add_argument("--media-type")
    output.add_argument("--schema-version")

    init_run = subparsers.add_parser("init-run", help="create a multi-project portfolio run")
    init_run.add_argument("run_dir", type=Path)
    init_run.add_argument("--run-id", required=True)
    init_run.add_argument("--governance-ref")

    attach = subparsers.add_parser("add-room", help="attach a validated room to a portfolio run")
    attach.add_argument("run_dir", type=Path)
    attach.add_argument("--room", required=True, type=Path)
    attach.add_argument("--priority", required=True, type=int)

    validate_run = subparsers.add_parser("validate-run", help="validate a multi-project portfolio run")
    validate_run.add_argument("run_dir", type=Path)

    cohort = subparsers.add_parser("run-cohort", help="run the autonomous cohort orchestration loop")
    cohort.add_argument("run_dir", type=Path)
    cohort.add_argument("--once", action="store_true", help="evaluate at most one decision per eligible room")
    cohort.add_argument("--judge-adapter", dest="judge_adapter")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "init-room":
            governance_ref = args.governance_ref or discover_governance_ref()
            path = init_room(
                args.project_dir,
                project_name=args.project_name,
                repository=args.repository,
                project_ref=args.project_ref,
                canonical_path=args.canonical_path,
                governance_ref=governance_ref,
                governance_repository=args.governance_repository,
                regime=args.regime,
            )
            print(path)
            return 0
        if args.command == "init-sprint":
            path = init_sprint(
                args.room,
                sprint_id=args.sprint_id,
                objective=args.objective,
                success_criterion=args.success_criterion,
                isolation_mode=args.isolation_mode,
                work_path=args.work_path,
                branch=args.branch,
            )
            print(path)
            return 0
        if args.command == "attach-output":
            output = attach_output(
                args.room,
                args.artifact,
                kind=args.kind,
                name=args.name,
                media_type=args.media_type,
                schema_version=args.schema_version,
            )
            print(output["path"])
            return 0
        if args.command == "init-run":
            governance_ref = args.governance_ref or discover_governance_ref()
            path = init_portfolio_run(args.run_dir, run_id=args.run_id, governance_ref=governance_ref)
            print(path)
            return 0
        if args.command == "add-room":
            add_room(args.run_dir, room=args.room, priority=args.priority)
            print(args.run_dir / "portfolio-run.json")
            return 0
        if args.command == "validate-run":
            errors = validate_portfolio_run(args.run_dir)
            if errors:
                for error in errors:
                    print(f"ERROR: {error}", file=sys.stderr)
                return 1
            print("VALID")
            return 0
        if args.command == "run-cohort":
            judge_adapter = resolve_judge_adapter(args.judge_adapter)
            errors, records = run_cohort(args.run_dir, once=args.once, judge_adapter=judge_adapter)
            if errors:
                for error in errors:
                    print(f"ERROR: {error}", file=sys.stderr)
                return 1
            for record in records:
                print(f"{record.room_id}: {record.decision} ({record.reason})")
            return 0
        errors = validate_room(args.room, close=args.close)
        if errors:
            for error in errors:
                print(f"ERROR: {error}", file=sys.stderr)
            return 1
        print("VALID")
        return 0
    except (ContractError, JudgeAdapterError, ExecutorError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
