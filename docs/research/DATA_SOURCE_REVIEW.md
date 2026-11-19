# Historical Order Book Data Source Review

Start with a concrete Bybit BTC/USDT historical L2 feed. Record the exact product and source before acquiring a sample.

| Area | Evidence to collect |
| --- | --- |
| Access and coverage | Source URI, product, symbol, date range, depth, archive format, and sample size |
| Initialization | Snapshot cadence, snapshot completeness, and the rule for starting from a snapshot |
| Updates | Quantity semantics, deletes, side, update granularity, and handling of resets |
| Ordering and continuity | Sequence scope, ordering guarantees, duplicate behavior, and which missing events can be detected |
| Time | Timestamp meanings, units, effective precision, tie handling, and reception time availability |
| Quality | Parse failures, crossed or empty books, discontinuities, and sufficient trades for any trade-derived feature |
| Usage terms | Download rights, internal use, what can be redistributed, and the date reviewed |

Capture a source URI, acquisition date, and checksum for a small sample. Run a repeatable structural check against the file. Record which replay guarantees are supported and document any gaps in the evidence. Compare alternative sources if the candidate cannot establish an initial book state and an unambiguous update order for usable segments.
