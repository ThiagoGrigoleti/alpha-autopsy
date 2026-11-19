# ADR 0003 — Simulator Conformance Core

**Status:** Accepted. The base core is integrated, with M1 hardening in review.

## Decision

Focus RIFT-Bench on independent accounting and order-lifecycle conformance. Use one offline Python package with a trace verifier, a qualified input boundary, the tested CE-02 exact ledger and lifecycle logic, and deterministic text and JSON reports. Keep collectors and engine dependencies isolated. Record the source and assumptions alongside the verdicts. Python 3.12 is the default. Python 3.13 compatibility is retained.

CE-03 demonstrated reuse across three engines and observable mutation families. The competitive review shows mature replay, simulation and reporting capabilities, plus engine-specific accounting suites. A portable accounting protocol with explicit capture limits is the smaller defensible product.

## Consequences

The source layout and dependency isolation from [ADR 0002](0002-rift-bench-scope.md) still apply. The stale-feed, ranking, and reference-simulator roadmap is superseded. Keep the original CE-02 oracle at its hashed research path and mechanically extract a copy into the package. Regression tests bind the packaged implementation to saved oracle verdicts so future changes are explicit. Existing collector commands reproduce the fixtures without changing their manifests.

The [v1 contract](../architecture/CAPTURE_V1.md) qualifies only the stated semantics. Public distribution requires review of repository and dependency terms. Backtrader is a separate GPLv3+ experiment dependency.

M1 requires normalized clocks and capture ordering before evaluation. It keeps the CE-02 financial formulas and preserves the first contradictory checkpoint when a subsequent lifecycle failure ends replay. The installed verifier stays engine-free. [Capture and release decisions](../ops/RELEASE_COMPLIANCE.md)
