# PRIVATE MAINTAINER DISCLOSURE DRAFT — `nkaz001/hftbacktest` (DO NOT SEND)

> **STATUS: STRICTLY PRIVATE DRAFT.** Prepared under RIFT-Bench M5.11 for owner review only. Do **NOT** open an upstream issue, submit a PR, contact maintainers, or publish externally without explicit owner authorization.

---

## Upstream Prior-Documentation Audit (as of 2026-12-14)

| Defect ID | Mechanism | Public Prior-Art Status (GitHub Search Audit) |
| :--- | :--- | :--- |
| **`DISC-HFT-01`** | `local.rs:102` ignores `Status::PartiallyFilled` responses in `process_recv_order` | **Previously publicly documented** in `nkaz001/hftbacktest#316` (*"Partial fills of resting orders are never applied to position/balance"*). Distinct from `#312` / PR `#331` (exact-exhaustion `>` vs `>=` cleanup crash). |
| **`DISC-HFT-02`** | `partialfillexchange.rs:418-648` (`ack_new`) calls `fill::<false>` across multi-level taker sweeps (`GTC`/`IOC`/`FOK`/`Market`), overwriting earlier fill chunks before local receives them and dropping IOC partial-then-expire fills | **Newly discovered by this project**; no matching public issue, PR, or release note was located in our public GitHub search of `nkaz001/hftbacktest` as of 2026-12-14. |
| **`DISC-HFT-03`** | `local.rs:102` invokes `state.apply_fill(&order)` *before* checking `order.req == Status::Rejected` (`line 109`), causing `cancel()` or `modify()` on an already-`Filled` order to double-count `position`, `balance`, `fee`, and `num_trades` on **both `PartialFillExchange` and default `NoPartialFillExchange`** | **Newly discovered by this project**; no matching public issue, PR, or release note was located in our public GitHub search of `nkaz001/hftbacktest` as of 2026-12-14. |

---

## Draft Technical Report for Maintainers (Unsent)

**Subject:** Three local accounting discrepancies in `hftbacktest 2.4.4` (`a244a14`): partial-fill omission (#316), multi-level taker sweep / IOC partial loss, and rejected-cancel/modify fill double-counting

### Summary

While testing `hftbacktest` `py-v2.4.4` / `rust-v0.9.4` (commit `a244a14`), we reproduced issue `#316` and identified two additional local accounting defects in `local.rs` / `l3_local.rs` / `partialfillexchange.rs`:

1. **`PartiallyFilled` responses are never applied to `State` (`local.rs:102` / `l3_local.rs`)** — affects `PartialFillExchange` across `2.0.0–2.4.4`.
2. **Multi-level taker sweeps and IOC partial fills lose earlier fills (`partialfillexchange.rs:418-648`)** — `ack_new` invokes `fill::<false>` across multiple price levels without emitting intermediate fill responses, overwriting `order.exec_qty` so only the last level (or `0` on IOC expire) reaches `local.rs` (e.g., sweeping `5 @ 101` + `7 @ 102` reports final `position = 7` instead of `12`; IOC qty `10` against depth `5` reports `position = 0` instead of `5`). Confirmed across `2.1.1–2.4.4`.
3. **Rejected `cancel()` / `modify()` on an already-`Filled` order double-counts the fill (`local.rs:102` vs `109`)** — `if order.status == Status::Filled { self.state.apply_fill(&order); }` runs *before* checking `order.req == Status::Rejected`. When a late `cancel()`/`modify()` is rejected on a filled order, the rejected response still carries `status == Status::Filled` and re-applies `apply_fill`, doubling `position`, `balance`, `fee`, and `num_trades` (`5 -> 10`). **Affects both `PartialFillExchange` and the default `NoPartialFillExchange`**. Confirmed unaffected in `2.0.0–2.1.0`, affected in `2.1.1–2.4.4`.

### Caution Against Naive One-Line Fix

Simply changing `order.status == Status::Filled` to `matches!(order.status, Status::Filled | Status::PartiallyFilled)` in `local.rs:102` **introduces two new double-counting regressions** whenever `modify()` or a cancel/fill race occurs on a `PartiallyFilled` order (`position 10` vs `5` and `25` vs `20`), because non-execution responses still carry the order's `PartiallyFilled` status and stale `exec_qty`.

### Validated Candidate Fix Strategy

1. Guard `apply_fill` in `local.rs` and `l3_local.rs` so fills are applied only on genuine execution responses (`order.req != Status::Rejected`) and only for newly executed incremental quantity (`exec_qty > 0`), resetting/clearing `exec_qty` on non-execution responses (cancel/modify/expire/reject).
2. Emit per-level fill responses (or accumulate cleanly) in `partialfillexchange.rs` `ack_new` so multi-level taker sweeps and IOC partial-then-expire fills are preserved.

In our local Rust test harness on `a244a14`, this surgical patch moved our 15-case forensic matrix from `3/15` (baseline) and `7/15` (naive 1-line fix) to **`15/15` PASS** while keeping all **`22/22` upstream `cargo test --lib` tests passing** with zero regressions.

### Attached Evidence (Private Package)

Self-contained private package with SHA-256 manifest, MIT license notice, RIFT-free `standalone_repro.py`, Rust integration test `m44_forensic_intervention.rs`, and `candidate_fix.patch` stored locally at `D:\Projetos\_artifacts\rift-bench\forensics\m4-evidence-package\`.
