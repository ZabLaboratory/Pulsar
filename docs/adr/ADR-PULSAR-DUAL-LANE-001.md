# ADR-PULSAR-DUAL-LANE-001 — Two hot lanes and stable video views

English digest of Atlas-3's `draft-r2-dual-lane-20260828` and the approved
`amendment-1-draft-r1-ac12-boundaries-20260831`. Use the original record
for the exact approval payloads, stage mapping, failure analysis and
signatures. The canonical Amendment 1 body SHA-256 is
`eace0e37a0588d11983de31b4a49b13bb58b52af7809c6e344a7f316032cbba9`.
See also the [Amendment 2 reference](ADR-PULSAR-DUAL-LANE-001-Amendment-2-reference.md).

## Decision and invariants

- **I1–I6** Maintain simultaneous A/B producers with independently mutable
  scene roots. Only immutable metadata may be shared. Program and Preview
  are logical roles. Keep both views stable and attach encoder, stream,
  recording and returns once. Never rebind an active encoder's `video_t`.
- **I7–I9** Swap the route atomically at a frame boundary without rebuilding
  producers. Freeze unversioned mutations on both sides until commit. Only
  then may the former OnAir lane be prepared as Preview. Editing Preview
  must leave Program untouched.
- **I10–I11** Correlate command ID, intent ID, expected revisions and server
  sequence. Reject stale requests without mutation. Replay identical retries,
  reject conflicting payloads and never commit the same command twice.
- **I12–I14** Keep one explicit Program audio route. Namespace private
  mappings by runtime instance and award one explicit lease for legacy
  DirectShow aliases. Measure each media boundary independently.

Rebuilding the encoder, swapping surfaces, locking one lane for copies or
adding only command revisions fails one or more lifetime and atomicity
requirements. The hot design consumes resources even when no switch occurs.

## Acceptance

| Criteria | Required observations |
|---|---|
| AC-01–03 | At least 100 consecutive warm 1080p60 Takes per codec (x264 and NVENC). Stable producers, views, output bindings and frame/PTS identities. No mixed frames. |
| AC-04 | In 100 sequences, reject or safely queue mutations between acceptance and commit. Observe 30 frames after each Preview change without altering Program. |
| AC-05–06 | At least 1,000 controlled retries or concurrent attempts. Same result for identical retries. No second commit, stale mutation or revision change. |
| AC-07–08 | From acceptance to first valid Program frame, p95 at most 50 ms raw and 75 ms on the DirectShow return. Use at least 100 warm Takes per codec at each boundary. |
| AC-09–11 | Monotonic common audio over 100 Cuts. Four concurrent instances with isolated paths, ports, logs, recordings and mappings. Reject a second legacy lease or use dedicated names. Capture complete IDs and revisions even for rejections. |
| AC-13–14 | Compare WGC + CEF + NVENC cost with the historical +0.091 ms/frame and +3.13 MB reference. Timeout, abort, stale rejection and rollback must preserve the current mapping without ambiguous leases or active rebinds. |

## Amendment 1 — AC-12a and AC-12b

Run independent x264 and NVENC campaigns with at least 100 observed warm-up
and 100 measured Takes each. Select the first producer video packet at or
after both the committed frame and PTS. Match instance, session, codec,
command, intent, post-commit revisions, frame, monotonic video index,
rational PTS/DTS and a single stable calibrated FLV mux offset interval.
Fail missing, duplicate, ambiguous, out-of-order or out-of-bound matches.

- **AC-12a** Measure `packet_callback_monotonic_ns` to
  `receiver_observed_normalized_ns` on that exact packet. Report count,
  raw p50/p95/p99/max, clock bound and conservative p95. Each codec must
  stay within 15 ms including the bound.
- **AC-12b** Publish acceptance-to-receiver latency for the same packets
  with count, p50/p95/p99/max and each stage along
  `TakeAccepted → CTS → FER → FERC → PIR → callback → receiver`. No r2
  pass threshold applies. Missing disclosure leaves AC-12 unproven.

The receiver/demux observation cannot establish decoded pixels, player
presentation or physical display. The historical uncorrelated first packet
measured liveness only. Optional transitions, independent Preview audio,
AFV and full soak require separate qualification. Use the [canary guide](../runbooks/pulsar-dual-lane-canary.md)
and [latency protocol](../runbooks/probe-take-latency.md) for execution.

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/adr/ADR-PULSAR-DUAL-LANE-001.md)
