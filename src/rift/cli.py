"""Command-line entry point for RIFT-Bench."""

import sys
from argparse import ArgumentParser
from importlib.metadata import version
from pathlib import Path

from .conformance import verify_capture
from .conformance.report import describe, write_report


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
    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return 0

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
