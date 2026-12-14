"""Subprocess-isolated native simulator adapter contracts and capability manifests."""

from .manifest import (
    CAPABILITY_MANIFEST_VERSION,
    ENGINE_CAPABILITIES,
    EngineCapability,
    export_capability_matrix,
    filter_engines_by_capability,
    get_engine_capability,
)
from .runner import AdapterRunResult, run_isolated_collector

__all__ = [
    "CAPABILITY_MANIFEST_VERSION",
    "ENGINE_CAPABILITIES",
    "AdapterRunResult",
    "EngineCapability",
    "export_capability_matrix",
    "filter_engines_by_capability",
    "get_engine_capability",
    "run_isolated_collector",
]
