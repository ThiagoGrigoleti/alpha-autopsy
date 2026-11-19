"""Command-line entry point for RIFT-Bench."""

from argparse import ArgumentParser
from importlib.metadata import version


def main() -> None:
    parser = ArgumentParser(
        prog="rift",
        description="Reliability & Intervention Framework for Trading Systems",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {version('rift-bench')}"
    )
    parser.parse_args()
    parser.print_help()
