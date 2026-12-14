"""MicroTrace v1-experimental: research-only evidence model for microstructure verification.

This package is deliberately OUTSIDE the production `rift` wheel (zero-dependency core is
unchanged). It verifies execution evidence as a partially ordered event graph with
explicit clock domains, provenance links and per-invariant applicability.
"""

from experiments.m5_microstructure.microtrace.contract import (
    SCHEMA_ID,
    ContractError,
    Event,
    Trace,
    parse_trace,
)
from experiments.m5_microstructure.microtrace.verifier import verify_microtrace

__all__ = [
    "SCHEMA_ID",
    "ContractError",
    "Event",
    "Trace",
    "parse_trace",
    "verify_microtrace",
]
