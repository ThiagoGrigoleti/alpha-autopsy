# Canonical Benchmark Assets

Add these assets when the corresponding contracts are defined.

| Path | Versioned contents |
| --- | --- |
| `scenarios/` | Synthetic input references, regime definitions, intervention parameters, and reproducible seed inputs |
| `manifests/` | Suite definitions that pin scenarios, policies, engine configurations, and seeds |
| `expected-properties/` | Invariants and expected relationships for known controls and synthetic ground truth |

Suite definitions describe what to run. A run manifest records what actually ran, including resolved parameters, data fingerprints, code and dependency versions, and outputs. Store run manifests and generated reports under the local `artifacts/` directory.
