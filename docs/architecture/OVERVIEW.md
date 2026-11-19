# Architecture Overview

The initial system is a single Python package. Add the modules as their contracts are established. Keep the research and simulation components callable independently of the presentation layer.

1. **Market data** acquires historical files, records provenance, normalizes events, and validates the input. The order book module consumes ordered snapshots and updates and produces reconstructed states through deterministic replay.
2. **Features** consume reconstructed states and trades with explicit information availability times. Their outputs feed statistical research and model evaluation.
3. **Models and validation** define forecast targets and evaluate predictions on chronological splits. Each run records its configuration, data identity, and metrics.
4. **Execution and falsification** combine out-of-sample predictions with historical replay and explicit assumptions for fees, latency, liquidity, and fills. Reports separate statistical forecast quality from simulated economic outcomes.
5. **Dashboard** reads the recorded experiment artifacts and presents the data, estimates, and assumptions needed to inspect each run.

Define event, timestamp, and sequence semantics after inspecting the candidate feed. Persist normalized data only after the source ordering and gap behavior are understood. See the [data source review](../research/DATA_SOURCE_REVIEW.md).
