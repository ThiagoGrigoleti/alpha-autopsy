"""Command-line entry point for RIFT-Bench."""

import sys
from argparse import ArgumentParser
from importlib.metadata import version
from pathlib import Path

from .conformance import verify_capture
from .conformance.comparison import (
    compare_captures,
    describe_comparison,
    write_comparison,
)
from .conformance.report import describe, write_report
from .minimizer import describe_minimized, minimize_capture, write_minimized


def main() -> int:
    parser = ArgumentParser(
        prog="rift",
        description="Independent conformance testing for quantitative simulation engines",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {version('rift-bench')}"
    )
    commands = parser.add_subparsers(dest="command")
    verify = commands.add_parser("verify", help="Verify an existing normalized capture")
    verify.add_argument("--trace", required=True, type=Path, help="Input capture JSON")
    verify.add_argument("--scenario", help="Evaluate one named scenario")
    verify.add_argument(
        "--output", type=Path, help="New directory for report artifacts"
    )
    compare = commands.add_parser(
        "compare", help="Compare two normalized captures for one scenario"
    )
    compare.add_argument("--left", required=True, type=Path, help="Left capture JSON")
    compare.add_argument("--right", required=True, type=Path, help="Right capture JSON")
    compare.add_argument("--scenario", required=True, help="Scenario name")
    compare.add_argument(
        "--output", type=Path, help="New directory for comparison artifacts"
    )
    minimize = commands.add_parser(
        "minimize",
        help="Dependency-aware reduction of a failing Capture v1 scenario",
    )
    minimize.add_argument(
        "--trace", required=True, type=Path, help="Input capture JSON"
    )
    minimize.add_argument("--scenario", required=True, help="Failing scenario name")
    minimize.add_argument(
        "--output", type=Path, help="New directory for reduced counterexample artifacts"
    )
    minimize.add_argument(
        "--max-evals",
        type=int,
        default=2000,
        help="Maximum verifier evaluations during reduction",
    )
    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return 0

    if args.command == "minimize":
        try:
            meta, reduced_bytes = minimize_capture(
                args.trace.read_bytes(),
                scenario=args.scenario,
                max_evals=args.max_evals,
            )
            description = describe_minimized(meta)
            if args.output is not None:
                write_minimized(args.output, meta, reduced_bytes)
        except OSError as error:
            parser.exit(2, f"rift minimize: {error}\n")
        encoding = sys.stdout.encoding or "utf-8"
        print(
            description.encode(encoding, errors="backslashreplace").decode(encoding),
            end="",
        )
        return 0 if meta["preserved_signature"].get("status") == "FAIL" else 2

    if args.command == "compare":
        try:
            report = compare_captures(
                args.left.read_bytes(),
                args.right.read_bytes(),
                scenario=args.scenario,
            )
            description = describe_comparison(report)
            if args.output is not None:
                write_comparison(args.output, report, description)
        except OSError as error:
            parser.exit(2, f"rift compare: {error}\n")
        encoding = sys.stdout.encoding or "utf-8"
        print(
            description.encode(encoding, errors="backslashreplace").decode(encoding),
            end="",
        )
        return {"PASS": 0, "FAIL": 1}.get(report["status"], 2)

    try:
        report = verify_capture(args.trace.read_bytes(), scenario=args.scenario)
        description = describe(report)
        if args.output is not None:
            write_report(args.output, report, description)
    except OSError as error:
        parser.exit(2, f"rift verify: {error}\n")
    encoding = sys.stdout.encoding or "utf-8"
    print(
        description.encode(encoding, errors="backslashreplace").decode(encoding), end=""
    )
    return {"PASS": 0, "FAIL": 1}.get(report["status"], 2)
