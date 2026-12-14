"""Command-line entry point for RIFT-Bench."""

import sys
from argparse import ArgumentParser
from importlib.metadata import version
from pathlib import Path

from .campaign import format_report, run_campaign, verify_campaign_artifacts
from .conformance import verify_capture
from .conformance.comparison import (
    compare_captures,
    describe_comparison,
    write_comparison,
)
from .conformance.report import describe, write_report
from .minimizer import (
    TRACE_MINIMIZER_MODES,
    describe_minimized,
    minimize_capture,
    write_minimized,
)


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
    minimize.add_argument(
        "--mode",
        choices=TRACE_MINIMIZER_MODES,
        default="discrepancy",
        help="Signature preservation mode (default: discrepancy)",
    )
    campaign = commands.add_parser(
        "campaign",
        help="Execute a declarative, reproducible local verification campaign",
    )
    campaign.add_argument(
        "--config", required=True, type=Path, help="Declarative campaign JSON config"
    )
    campaign.add_argument(
        "--output", required=True, type=Path, help="Campaign output directory"
    )
    campaign.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Bounded local worker count (1..4, default 1)",
    )
    campaign.add_argument(
        "--resume",
        action="store_true",
        help="Resume from existing checkpoint.jsonl in --output",
    )
    campaign.add_argument(
        "--task-timeout",
        type=float,
        default=None,
        help="Optional per-task timeout in seconds",
    )
    verify_art = commands.add_parser(
        "verify-artifacts",
        help="Verify SHA-256 manifest, checkpoint checksums, and deduplicated artifacts",
    )
    verify_art.add_argument(
        "--dir", required=True, type=Path, help="Campaign output directory to audit"
    )
    rep_cmd = commands.add_parser(
        "report",
        help="Format a campaign, verify, minimizer, or native bundle JSON report as text, markdown, or static HTML",
    )
    rep_cmd.add_argument(
        "--input", required=True, type=Path, help="Input report JSON file"
    )
    rep_cmd.add_argument(
        "--format",
        choices=("text", "markdown", "html"),
        default="text",
        help="Output format (default: text)",
    )
    rep_cmd.add_argument(
        "--output", type=Path, help="Optional output file path instead of stdout"
    )
    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return 0

    if args.command == "verify-artifacts":
        import json

        result = verify_campaign_artifacts(args.dir)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["valid"] else 1

    if args.command == "campaign":
        try:
            summary = run_campaign(
                args.config,
                args.output,
                workers=args.workers,
                resume=args.resume,
                task_timeout_sec=args.task_timeout,
            )
            description = format_report(summary, fmt="text")
        except (OSError, ValueError) as error:
            parser.exit(2, f"rift campaign: {error}\n")
        encoding = sys.stdout.encoding or "utf-8"
        print(
            description.encode(encoding, errors="backslashreplace").decode(encoding),
            end="",
        )
        return 0 if summary["failure_count"] == 0 else 1

    if args.command == "report":
        import json

        try:
            payload = json.loads(args.input.read_text(encoding="utf-8"))
            rendered = format_report(payload, fmt=args.format)
            if args.output is not None:
                args.output.write_text(rendered, encoding="utf-8")
            else:
                encoding = sys.stdout.encoding or "utf-8"
                print(
                    rendered.encode(encoding, errors="backslashreplace").decode(
                        encoding
                    ),
                    end="",
                )
        except (OSError, ValueError) as error:
            parser.exit(2, f"rift report: {error}\n")
        return 0

    if args.command == "minimize":
        try:
            meta, reduced_bytes = minimize_capture(
                args.trace.read_bytes(),
                scenario=args.scenario,
                max_evals=args.max_evals,
                mode=args.mode,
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
