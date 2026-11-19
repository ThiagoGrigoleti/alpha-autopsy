# TickChaos Technical Audit

**RIFT-002 · 2026-11-19.** TickChaos already provides declarative, seeded packet perturbations and testable transport metrics. In a synthetic fixture, the same packet loss changed a policy decision, and a freshness guard prevented the resulting quote. The audit harness supplied the reference trace, decision alignment, guard, and constraint check. An integrated quantitative experiment protocol remains a differentiation hypothesis.

## Version, license, and scope

- Audited default-branch commit `6288bbb391430c2886672709adc4b0bf96ad8524`, with Cargo version `0.1.0`, Rust minimum `1.96`, and MIT license. The published `v0.1.0` tag resolves to `f241712136b628e5dfff71e0f32776c68b004d8c`. The tests below ran on the newer pinned commit. [Commit][commit] · [Cargo metadata][cargo] · [License][license] · [Release][release]
- GitHub listed one release, dated 2026-08-10, and a latest push of 2026-09-08 in repository metadata. The repository was unarchived. The pinned source defines CI for formatting, lint, tests, minimum Rust version, Miri, and dependency checks. These are point-in-time maintenance signals. [Repository metadata][repo-meta] · [Upstream CI definition][ci]
- Use the [E0–E3 rubric](hftbacktest-audit.md#reviewed-versions-and-evidence). The source review covered the binary, scenario parser, transport and protocol layers, effects and operators, metrics and reports, tests, and the latency example. Feature searches are bounded to that surface and commit.

## Architecture and effect semantics

| Area | Finding |
| --- | --- |
| Proxy input and output | **E2/E3.** The CLI reads a TOML `Scenario` with a seed, socket endpoints, optional protocol, queue bound, and ordered operators. At runtime a `Packet` holds bytes, an optional extracted sequence, and a local monotonic reception timestamp. `Proxy<T: PacketTransport>` receives a packet, calls the flow, and forwards or schedules the payload for its configured destination. The upstream test suite verified loopback passthrough. [CLI][main] · [Scenario][scenario] · [Packet][packet] · [Transport interface][transport] · [UDP I/O][udp] · [Proxy][proxy] |
| Operator composition | **E2/E3.** `Flow::decide` evaluates operators in configuration order and stops at the first non-forward effect. Later operators can still act after a sequence-specific operator returns `Forward`. The audit reproduced this with a sequence-free synthetic packet. [Flow][flow] · [Effects][operator] · [Audit probe](tickchaos-probe.rs) |
| Loss and sequence gaps | **E3.** The suite verified random-drop operators and targeted loss using synthetic MoldUDP64 datagrams. `DropSeq` matches a datagram's header sequence. `GapBurst` selects an inclusive range of starting sequences. The extractor reads the sequence from a minimum-length header and leaves session and message count uninterpreted, so the selected unit is the whole datagram even when it carries several messages. [Dropper][dropper] · [DropSeq][drop-seq] · [GapBurst][burst] · [Extractor][extractor] · [Protocol test][e2e-protocol] |
| Duplication, jitter, and reorder | **E3** for the operator behavior and upstream loopback delay and duplicate tests. Duplicates schedule a second copy with nominal zero delay. Jitter samples a duration within its configured bounds. The reorder operator holds selected packets for a fixed duration, allowing later arrivals to overtake. **E2** for that end-to-end ordering mechanism. The recorded tests assert hold effects and delayed delivery. [Duplicator][duplicate] · [Jitter][jitter] · [Reorder][reorder] · [Proxy delivery][proxy] · [Loopback tests][e2e-udp] |
| Metrics and report | **E2/E3.** The Rust snapshot exports six counters. Successful transport sends increment `forwarded`, including duplicate copies if sent. Delayed and duplicated counters reflect admission to the delay queue. Queue saturation has a separate counter. The optional control plane exposes the snapshot and can publish a replacement operator flow. The shutdown TOML reports seed, uptime, and counters. Data delivery at the downstream policy and its decisions require separate observation. [Counters][stats] · [Control plane][control] · [Proxy][proxy] · [Report][report] |
| Protocol scope | **E2.** The scenario wires raw/no sequence extraction or MoldUDP64. Source also contains FIX framing and a TCP connection abstraction. The CLI instantiates the UDP transport and the release describes the FIX relay and session operators as future work. [Scenario][scenario] · [CLI][main] · [Release notes][changelog] |

## Determinism

**E3.** The upstream determinism tests compared 10,000 effects for a fixed drop/duplicate/jitter flow. The same seed repeated the effect vector, and the two tested distinct seeds differed. This verifies the decision stream under those controlled inputs. [Determinism tests][determinism]

**E3 counterexample to seed-only replay.** With the same seed, two identical synthetic payloads, and a one-packet-per-second limiter, the second effect was `Drop` when arrivals were 100 ms apart and `Forward` when they were 1 s apart. `RateLimiter` refills from `received_at` without drawing from the RNG. Real UDP transport supplies an `Instant` on arrival. **E2.** Actual send order and queue overflows also depend on socket arrival and timer scheduling. The shutdown report includes wall-clock uptime. The README's broad bit-for-bit claim is therefore stronger than the implementation and tests support. [Audit probe](tickchaos-probe.rs) · [Rate limiter][rate] · [UDP clock][udp] · [Proxy][proxy] · [README claim][readme]

The flow shares a PRNG across operators. In paired runs, changing operator order or when the flow short-circuits can change which draws later operators receive. Matching a seed helps document the run. A replay contract also needs ordered input and clock semantics, and a paired stochastic protocol must define how randomness is aligned. [Flow][flow] · [Proxy][proxy]

## Paired decision probe

**E3 with an external evaluator.** At four fixed slots the synthetic reference prices were `102, 95, 104, 99`. The policy quotes when its last delivered price exceeds `100`. The guard pauses when the current synthetic slot has no fresh observation. The probe holds the reference trace and seed fixed and calls the upstream `Flow` with either passthrough or a single drop. An unsafe quote in this fixture means quoting when the reference price is at or below `100`.

| Case | Decisions at slots 1–4 | Unsafe quotes in the fixture |
| --- | --- | ---: |
| Passthrough, plain or guarded | Quote, StayOut, Quote, StayOut | 0 |
| Second observation missing, plain | Quote, Quote, Quote, StayOut | 1 |
| Second observation missing, guarded | Quote, Pause, Quote, StayOut | 0 |

The no-fault runs agree, the fault changes the second decision, and the guard prevents the predeclared violation. This demonstrates that transport effects can feed a paired policy test. Its freshness rule assumes a known cadence and the outcome is a synthetic decision constraint. Production timing, fills, P&L, and guard efficacy in other scenarios remain unverified. [Runnable fixture](tickchaos-probe.rs)

## Overlap and integration

| Question | Disposition |
| --- | --- |
| Can TickChaos compare conditions? | **E2.** Its latency example measures direct socket and proxied paths and compares percentiles. Upstream loopback tests assert transport-specific controls. The example and tests provide prior art for baseline comparison and reproducibility at the transport layer. [Latency example][latency-example] · [Loopback tests][e2e-udp] |
| Does it supply paired decision and guard evaluation? | **E3 for feasibility through an external evaluator.** In the pinned CLI and public surfaces reviewed, the artifact is a single-run transport report. The search did not locate a product-level pairing contract, quantitative decision or guard metrics, or a cross-engine reliability envelope. The separation between the proxy counters and the external fixture demonstrates the missing inputs for this audited workflow. Equivalence in other projects and versions remains open. [Report][report] · [Probe](tickchaos-probe.rs) |
| Can RIFT-Bench reuse it? | **E2/E3.** Keep it as an optional transport fixture or source of validated effects. The Rust library exposes `Flow`, `PacketTransport`, and packet types. The in-memory probe consumed `Flow` directly. A RIFT-Bench integration would need a reproducible input trace and a receiver that emits canonical observations with timestamps and identity, then align policy decisions outside the proxy. [Library][library] · [Transport][transport] · [Probe](tickchaos-probe.rs) |

**Revised testable contribution.** Given one versioned scenario and reference, verify a no-fault control and a known fault on aligned decision slots, then report decision divergence and constraint violations with provenance. Evaluate whether existing tools deliver that same workflow for more than one engine with comparable semantics. TickChaos already supplies packet interventions, and [HftBacktest](hftbacktest-audit.md) already supplies historical replay, order clocks, and execution models. Preserve the HftBacktest #316 fixture as a candidate second test: a 5-unit partial and a 15-unit final execution should produce position 20 and both fee charges when the tested engines share the same fill and accounting assumptions.

## Initial triage for the next deep audit

Triage inspected pinned primary sources and license texts. The candidates below have no local runtime evidence in this pass.

| Priority | Candidate and pin | Evidence that raises or lowers priority |
| --- | --- | --- |
| **Next** | **NautilusTrader `v1.231.0`** · `27a8e54` · LGPL-3.0 | **E1/E2.** The release documents independent configurable backtest runs across data and venues. The code exposes replay and per-run configuration, seeded and partial-fill models, configurable latency, and a risk engine with trading states and order controls. This is the strongest overlap with the proposed end-to-end pairing and guard workflow. Test whether the existing run API, strategy callbacks, and risk events support a native paired comparison and preserve both chunks of a matched partial-fill fixture. [Run API][nautilus-runs] · [Fill models][nautilus-fill] · [Latency model][nautilus-latency] · [Risk engine][nautilus-risk] · [License][nautilus-license] |
| **Then** | **ABIDES** · `c4bf157` · BSD-3-Clause | **E2.** The pinned Python kernel uses a priority queue and sender-to-recipient latency. Its market replay configuration seeds the simulation and couples an exchange agent with a replay agent. It is a strong candidate to challenge RIFT-Bench's control of simulated observation and counterfactual experiments inside one agent-based ecosystem. [Kernel][abides-kernel] · [Replay configuration][abides-replay] · [License][abides-license] |
| **Then** | **QuantReplay `v13`** · `39111b6` · Apache-2.0 | **E1/E2.** The docs describe file and generated replay and a FIX-facing multi-venue simulator. The source includes a matching engine and per-listing seed derivation. It is relevant for external protocol and execution conformance. The documented setup includes PostgreSQL, making runtime qualification a separate task with a verified local database. [Project docs][quantreplay-readme] · [Matching engine][quantreplay-match] · [Seed derivation][quantreplay-seed] · [License][quantreplay-license] |

## Reproduction and limits

Executed on Kali Linux under WSL2, x86_64, with Rust and Cargo `1.96.0` and the pinned `Cargo.lock`. The unmodified upstream suite had **119 passed, 1 ignored** and zero failures. The ignored test is upstream's timing-sensitive performance assertion. The three audit probes then passed separately. Networked upstream test fixtures use loopback sockets. The custom audit uses in-memory synthetic data.

From a disposable upstream checkout at `6288bbb391430c2886672709adc4b0bf96ad8524`, using the Rust toolchain listed above:

```sh
cargo fetch --locked
cargo test --locked --offline --lib --bins --tests
cp /path/to/rift-bench/docs/competitive/tickchaos-probe.rs tests/rift_audit.rs
cargo test --locked --offline --test rift_audit -- --nocapture
```

Hosted RIFT-Bench CI startup is tracked in [infrastructure issue #22](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/22).

[commit]: https://github.com/mirotvoretts/tickchaos/commit/6288bbb391430c2886672709adc4b0bf96ad8524
[cargo]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/Cargo.toml#L1-L35
[license]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/LICENSE
[release]: https://github.com/mirotvoretts/tickchaos/releases/tag/v0.1.0
[repo-meta]: https://api.github.com/repos/mirotvoretts/tickchaos
[ci]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/.github/workflows/ci.yml
[library]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/lib.rs
[main]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/main.rs#L13-L74
[scenario]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/config/scenario.rs#L11-L94
[packet]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/domain/packet.rs#L5-L29
[transport]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/transport/mod.rs
[udp]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/transport/udp.rs#L82-L102
[proxy]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/backgrounds/proxy.rs#L36-L135
[flow]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/flows/flow.rs#L4-L24
[operator]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/domain/operator.rs
[dropper]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/scripts/dropper.rs
[drop-seq]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/scripts/drop_seq.rs#L9-L35
[burst]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/scripts/gap_burst.rs
[extractor]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/protocols/moldudp64.rs#L3-L20
[e2e-protocol]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/tests/e2e_protocol.rs
[duplicate]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/scripts/duplicator.rs
[jitter]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/scripts/jitter.rs
[reorder]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/scripts/reorderer.rs
[e2e-udp]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/tests/e2e_udp.rs
[stats]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/backgrounds/stats.rs#L4-L36
[control]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/backgrounds/control_plane.rs#L49-L74
[report]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/main.rs#L76-L110
[changelog]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/CHANGELOG.md
[determinism]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/tests/determinism.rs
[rate]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/src/scripts/rate_limiter.rs#L20-L45
[readme]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/README.md#L65-L67
[latency-example]: https://github.com/mirotvoretts/tickchaos/blob/6288bbb391430c2886672709adc4b0bf96ad8524/examples/latency.rs#L209-L230
[nautilus-runs]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/docs/concepts/backtesting/apis-and-runs.md
[nautilus-fill]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/models/fill.pyx
[nautilus-latency]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/models/latency.pyx
[nautilus-risk]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/crates/risk/src/engine/mod.rs
[nautilus-license]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/LICENSE
[abides-kernel]: https://github.com/abides-sim/abides/blob/c4bf157678928934417aba6073eb0651aeaf6d15/Kernel.py
[abides-replay]: https://github.com/abides-sim/abides/blob/c4bf157678928934417aba6073eb0651aeaf6d15/config/marketreplay.py
[abides-license]: https://github.com/abides-sim/abides/blob/c4bf157678928934417aba6073eb0651aeaf6d15/LICENSE.txt
[quantreplay-readme]: https://github.com/Quod-Financial/quantreplay/blob/39111b63d24dc7e5a84fa758facbc2fbd9a49081/README.md
[quantreplay-match]: https://github.com/Quod-Financial/quantreplay/blob/39111b63d24dc7e5a84fa758facbc2fbd9a49081/project/trading_system/components/matching_engine/src/matching_engine.cpp
[quantreplay-seed]: https://github.com/Quod-Financial/quantreplay/blob/39111b63d24dc7e5a84fa758facbc2fbd9a49081/project/generator/src/random/seed_hasher.cpp
[quantreplay-license]: https://github.com/Quod-Financial/quantreplay/blob/39111b63d24dc7e5a84fa758facbc2fbd9a49081/LICENSE
