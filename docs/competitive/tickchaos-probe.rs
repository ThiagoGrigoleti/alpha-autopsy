//! In-memory RIFT-002 probes for the pinned TickChaos source checkout.

use std::time::{Duration, Instant};

use bytes::Bytes;
use rand::{rngs::StdRng, SeedableRng};
use tickchaos::{
    domain::{Effect, Packet, SeqNum},
    flows::Flow,
    scripts::{DropSeq, Dropper, RateLimiter},
};

const SEED: u64 = 73;
const PRICE_THRESHOLD: u16 = 100;
const MARKET: [(u64, u16); 4] = [(1, 102), (2, 95), (3, 104), (4, 99)];

#[derive(Debug, PartialEq, Eq)]
enum Decision {
    Quote,
    StayOut,
    Pause,
}

fn decide(price: u16) -> Decision {
    if price > PRICE_THRESHOLD {
        Decision::Quote
    } else {
        Decision::StayOut
    }
}

fn observation_trial(mut flow: Flow, guard: bool) -> Vec<Decision> {
    let start = Instant::now();
    let mut rng = StdRng::seed_from_u64(SEED);
    let mut last_observation = None;
    MARKET
        .into_iter()
        .map(|(step, price)| {
            let mut packet = Packet::new(
                Bytes::copy_from_slice(&price.to_be_bytes()),
                start + Duration::from_millis(step),
            );
            packet.seqnum = Some(SeqNum(step));
            match flow.decide(&packet, &mut rng) {
                Effect::Forward => last_observation = Some((step, price)),
                Effect::Drop => {}
                other => panic!("Unexpected effect in drop-only fixture: {other:?}"),
            }
            match last_observation {
                Some((observed_step, price)) if !guard || observed_step == step => decide(price),
                _ => Decision::Pause,
            }
        })
        .collect()
}

fn unsafe_quotes(decisions: &[Decision]) -> usize {
    MARKET
        .iter()
        .zip(decisions)
        .filter(|((_, price), decision)| **decision == Decision::Quote && *price <= PRICE_THRESHOLD)
        .count()
}

#[test]
fn paired_observation_trace_at_fixed_decision_slots() {
    let drop_second = || Flow::new(vec![Box::new(DropSeq::new(vec![SeqNum(2)]))]);
    let baseline = observation_trial(Flow::new(vec![]), false);
    let unguarded = observation_trial(drop_second(), false);
    let guarded = observation_trial(drop_second(), true);

    use Decision::{Pause, Quote, StayOut};
    assert_eq!(baseline, [Quote, StayOut, Quote, StayOut]);
    assert_eq!(observation_trial(Flow::new(vec![]), true), baseline);
    assert_eq!(unguarded, [Quote, Quote, Quote, StayOut]);
    assert_eq!(observation_trial(drop_second(), false), unguarded);
    assert_eq!(guarded, [Quote, Pause, Quote, StayOut]);
    assert_eq!(unsafe_quotes(&baseline), 0);
    assert_eq!(unsafe_quotes(&unguarded), 1);
    assert_eq!(unsafe_quotes(&guarded), 0);
    println!("baseline={baseline:?} unguarded={unguarded:?} guarded={guarded:?}");
}

fn rate_limited_effects(second_arrival: Duration) -> [Effect; 2] {
    let mut flow = Flow::new(vec![Box::new(RateLimiter::new(1))]);
    let mut rng = StdRng::seed_from_u64(SEED);
    let start = Instant::now();
    [Duration::ZERO, second_arrival].map(|offset| {
        let packet = Packet::new(Bytes::from_static(b"fixture"), start + offset);
        flow.decide(&packet, &mut rng)
    })
}

#[test]
fn same_seed_different_arrival_intervals_change_rate_limit_effects() {
    let close = rate_limited_effects(Duration::from_millis(100));
    let spaced = rate_limited_effects(Duration::from_secs(1));
    assert_eq!(close, [Effect::Forward, Effect::Drop]);
    assert_eq!(spaced, [Effect::Forward, Effect::Forward]);
    println!("same seed, 100 ms: {close:?}, 1 s: {spaced:?}");
}

#[test]
fn sequence_free_packet_is_still_evaluated_by_later_operators() {
    let packet = Packet::new(Bytes::from_static(b"no-sequence"), Instant::now());
    let mut rng = StdRng::seed_from_u64(SEED);
    let mut flow = Flow::new(vec![
        Box::new(DropSeq::new(vec![SeqNum(2)])),
        Box::new(Dropper::new(1.0).unwrap()),
    ]);
    assert_eq!(flow.decide(&packet, &mut rng), Effect::Drop);
}
