# Ten-Week Roadmap

The planning range is 12–18 hours per week. The tests and deliverables below determine whether a milestone is complete. Keep the date and evidence for each completed milestone in the [project state](PROJECT_STATE.md) and [research log](RESEARCH_LOG.md).

| Week | Objective and work | Dependency | Deliverable and completion check | Risk or open decision |
| --- | --- | --- | --- | --- |
| 1 | Set up the repository, audit the candidate sources, write Research Specification v0.1, and inspect one real sample. | Accessible historical L2 sample and its terms. | Research spec, source review, sample checksum, and a passing structural test. | Source ordering, coverage, and redistribution rights. |
| 2 | Normalize timestamps and events, validate inputs, and write Parquet output. | Validated source semantics and sample. | A repeatable ingestion command and verified schema, counts, and provenance. | Sequence semantics, timestamps, and schema drift. |
| 3 | Reconstruct the book and implement deterministic replay. | Normalized event contract. | Tests for snapshots, deltas, order, and resets. Repeated replay produces identical states. | Gaps and the handling of unusable intervals. |
| 4 | Implement a small set of causal microstructure features and explore their distributions. | Replay and explicit information availability times. | Feature definitions, leakage checks on fixtures, and a report on real data. | Sparse observations and information unavailable from the selected feed. |
| 5 | Establish two baselines, a nonlinear model, and experiment tracking. | Feature and target definitions with chronological splits. | Reproducible runs with configuration, seed, and locked data identity. | Class imbalance and the nonlinear model's incremental value. |
| 6 | Evaluate out of sample, calibrate predictions, and run negative controls. | Versioned model runs and a fixed validation protocol. | Walk-forward results by horizon and regime, with uncertainty and control results. | Temporal dependence, overlapping labels, and multiple comparisons. |
| 7 | Simulate execution and measure the sensitivity to costs and latency. | Out-of-sample signals and ordered replay. | Versioned simulation assumptions and results for supported order types. | Partial fills, queue uncertainty, and measurable latency. |
| 8 | Stress-test results and document failure modes. | Baseline simulations and pre-specified tests. | Diagnostic report connecting each conclusion to run artifacts and assumptions. | Distinguishing weak signals from simulator limitations. |
| 9 | Build the dashboard and API around experiment artifacts. | Stable run artifacts and reporting contracts. | Integrated replay and experiment views with evidence traceable to run IDs. | Data size, query latency, and visualization scope. |
| 10 | Run final replication and benchmarks, prepare the technical paper, demo, and release materials. | Validated end-to-end pipeline and publication decisions. | Clean-environment reproduction, benchmark record, and candidate v1.0 materials. | Data permissions, license selection, and publication approval. |

Each week ends with a draft public communication asset, such as a chart or diagram, backed by a verified technical finding and prepared for review before publication.
