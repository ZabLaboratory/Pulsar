# Theseus

Theseus is an optional standalone Go service. Authenticated local H.264/AAC
producers can come and go while one downstream RTMP or RTMPS publication
remains open by default. An optional second destination receives the same
media over its own connection. Launch the service separately from the
renderer. See the [handoff tests](../README.md) for a loopback rehearsal.

## Start a circuit

From the repository's `trinity` directory, build with Go 1.24 or newer.

```sh
go build -o ./pulsar-theseus ./theseus
./pulsar-theseus --listen 127.0.0.1:1935 --target rtmp://127.0.0.1:1936/live --config-stdin --strict-contract
```

On Windows use `-o .\pulsar-theseus.exe`. Start the destination first.
Supply exactly one JSON line through a private stdin pipe. The following
values illustrate the schema and are not usable production credentials.

```json
{"stream_key":"destination-placeholder","ingest_token":"different-local-placeholder"}
```

Alternatively use `--credential-command /absolute/path/to/provider` instead
of `--config-stdin`. Theseus launches the executable once without a shell or
arguments. It must exit successfully within ten seconds and write the same
JSON line to stdout. Output is capped at 64 KiB. Diagnostics from the helper
are discarded. Provisioning, rotation and the helper's authentication belong
to the external supervisor. Theseus never passes the destination key to an
engine. Use a fresh, independent local token. The provider and the parent
are responsible for keeping their own diagnostics and process arguments
free of secrets. Go memory is garbage collected and immediate erasure is
not guaranteed. Core dumps are disabled on Unix. Configure crash collection
and process access separately on Windows.

Set each producer's custom RTMP server to `rtmp://127.0.0.1:1935/ingest`
and its stream key to the **local ingest token**. Both the listener and any
cleartext destination must use a numeric loopback address. For a remote
destination use `--target rtmps://host:443/app`, without credentials, query
or fragment. TLS 1.2 or newer and certificate verification are required.
`--platform-ca` replaces the root pool with a PEM bundle and
`--platform-server-name` sets the expected name.

The supervisor can read newline-delimited JSON on stdout. Wait for
`egress_published` followed by `ingest_listening`. An accepted publisher
gets a numeric `epoch` in `engine_publish`. Observe `generation_committed`,
`standby_ready`, `failover`, `generation_rejected`, `filler_started` and
the final `theseus_stats`. Keep draining stdout. Exit status 2 indicates
a configuration failure, 1 indicates an unavailable circuit or lost
final publication, and 0 indicates orderly shutdown. Interrupt or SIGTERM stops
the circuit. Theseus never retries an ambiguous downstream publish.

## Publish to two independent receivers

To mirror Program, start two receivers and add the second application URL.

```sh
./pulsar-theseus --listen 127.0.0.1:1935 --target rtmp://127.0.0.1:1936/live --secondary-target rtmp://127.0.0.1:1937/live --config-stdin --strict-contract
```

Use the same private input channel or credential helper with three distinct
values. These placeholders illustrate the input format.

```json
{"stream_key":"primary-placeholder","secondary_stream_key":"secondary-placeholder","ingest_token":"local-placeholder"}
```

Both URLs follow the same transport policy. The second destination uses its
own trust settings, `--secondary-platform-ca` and
`--secondary-platform-server-name`. Both endpoints are validated before
dialing. Theseus rejects a repeated host and port even with different
application paths. Operators must provision independent ingest sessions
and check DNS aliases, provider routing and shared infrastructure. Different
URLs and keys alone cannot prove independence.

In dual mode, `egress.go` opens both connections concurrently, once each.
The first confirmed publication enables ingest. For full redundancy wait
for both `egress_published` events, with `destination` equal to `primary`
and `secondary` in either order. The second event can follow
`ingest_listening`. Each connection has its own stream ID, acknowledgments,
write deadline and FIFO. A pending session queues the same sequence from
the beginning, including codec headers. A slow start can therefore produce
a delayed burst. Each queue holds up to 8,208 packets with a 64 MiB payload
budget including the current write. On overflow Theseus retires that
destination so the other writer can continue without dropping references.

Monitor `egress_failed` for `destination`, `reason` and the number of
confirmed connections still active in `egress_connections`. Reasons are
`connect`, `publish`, `connection`, `write` and `backpressure`. Zero
confirmed connections can be temporary while the other handshake is still
pending. Losing both destinations ends the circuit with exit status 1.
The relay never redials or resends a publish after an uncertain response.
Reconcile remote state before restarting. Neither destination repairs the
other and both rely on this process, host and local ingest. The relay's
last timestamp measures media submitted for delivery. Verify decoded media
at each receiver separately.

## Wire and handoff rules

- `main.go`, `core_*.go` own startup, credentials, lifecycle and the
  serialized relay loop. `rtmp.go`, `amf.go` and `publish.go` own bounded
  chunk assembly, commands, acknowledgement, ping and publish admission.
  Eight concurrent producer connections are allowed. Media before a
  successful publish is refused.
- `media.go` checks AVC configuration structure, SPS/PPS presence, AVCC
  NAL lengths and IDR type. It supports AAC-LC with 1024-sample mono or
  stereo frames at 44.1 or 48 kHz. Only allowlisted numeric metadata goes
  downstream. A strict contract compares complete AVC and AAC sequence
  headers. Without `--strict-contract`, a change discards the old GOP and
  requires fresh headers matching the new configuration and a fresh IDR.
  Decoder compatibility across a format change is not guaranteed.
- `relay.go` owns admission, retirement, clocks and fallback. One automatic
  standby retains its current GOP up to 10 seconds, 32 MiB or 8192 packets.
  A candidate replaces that standby only on a valid IDR. Disconnect or
  stalled video DTS (`--watchdog-ms 400`) promotes a fresh compatible GOP.
  Audio alone cannot reset the video watchdog. With no ready standby, the
  last IDR repeats every `--filler-video-ms 200` with silent AAC until the
  next admissible IDR. With video still advancing, an audio stall of 100 ms
  and a lag of at least 66 ms trigger silence. Repeated audio timestamps
  cannot postpone recovery. Gaps above 45 ms are filled on arrival within
  the bounded replay window. No transcoding is performed.
- Each track has monotonic output DTS. Across overlapping publishers the
  relay estimates offsets from median arrival times separately for audio
  and video, suppresses duplicate audio and replays the reference chain.
  `frame-accurate` and `frame-accurate-clamped` name correlation modes,
  which cannot prove identical source frames. For streams without
  reordering, aligned replay can compress overlapping video packets to
  1 ms intervals. `legacy-replay` uses the last video DTS plus one observed
  interval (33 ms initially), past the audio watermark.

### Choosing cadence and latency

Reordered AVC uses a cadence-preserving splice automatically. Pass
`--preserve-cadence` to apply the same policy to compatible streams
without B pictures. With predictive frames, the entire buffered GOP
must decode from its IDR. Replaying a second of overlapping pictures
at source spacing can add a second of content delay on each cut.
For operators prioritizing both spacing and freshness, use the flag
with an all-IDR encoder. Allow for the encoder's bitrate cost, buffering,
network latency and standby age.

For automatic all-IDR standby, `intra.go` keeps 250 ms of independent
pictures and audio for arrival estimates. For Studio stamps it keeps the
watchdog interval plus 250 ms, capped at 10 seconds. With the default
400 ms watchdog this gives 650 ms. The combined 32 MiB and 8,192 packet
limits can shorten either window. On promotion Theseus can send retained
packets in a burst. Continuous media timestamps do not guarantee uniform
network arrival intervals. On both dedicated Studio outputs set `PULSAR_STUDIO_INTRA=1`
and the same `PULSAR_STUDIO_CLOCK`, a fresh 16-character lowercase
hexadecimal show ID. Keep the two pipe names distinct. The encoders
prefix AVC keyframes with a local SEI containing the ID and selected
tick. With `--preserve-cadence` Theseus removes that prefix and seeks
the exact successor across a cut. A lagging standby can discard up to
12 ticks of overlap. An active repeated tag cannot suppress output
indefinitely. The ID is correlation data and confers no authority.

The first missing, repeated or unexpected tick after a stamped picture
emits `studio_discontinuity`. The shutdown counter
`studio_discontinuities` covers the circuit. Forwarding continues so
operators can diagnose the fault without terminating publication.

Check `alignment=studio-tick`, `intra_rewind_ms` and
`standby_lag_frames` in the handoff event. An absent, unrelated or
out-of-window stamp falls back to estimated timing. Decode the output
to verify picture continuity. Use the clock only with a dedicated [Studio](../studio/README.md)
Program. Arbitrary composites can break the tick association.

### Reordered AVC at a cut

`reorder.go` holds a future reference picture until the intervening
B pictures arrive. It uses the IDR's signed composition offset as the
expected presentation lead, allowing 2 ms of timestamp quantization.
For IPBB at 30 Hz this can hold two pictures for about 67 ms. The queue
has independent limits of 16 pictures, 32 MiB and 250 ms of media time.
On an implausible lead, a limit or a normal IDR boundary, it releases
the buffered pictures in decode order. Unusual ordering or variable
cadence can still produce gaps.

When a producer disappears or a planned cut commits, Theseus discards
its incomplete group. With a compatible standby it places the new IDR
one observed interval beyond the last published presentation time,
subject to increasing DTS. For steady video the relay carries fractional
milliseconds across cuts. It preserves AVC bytes and composition offsets.
Replaying the standby's full reference chain can repeat content and add
up to one GOP of delay per cut. A short GOP reduces this cost.

The relay correlates the original packet arrivals, suppresses overlapping
AAC and ignores relative arrival jitter below one AAC packet. It rounds
the first fresh AAC timestamp to the nearest access-unit boundary and
applies that phase to the rest of the track. The phase stays within
half a packet, up to 12 ms after rounding, and is excluded from the next
source-clock estimate. For a stamped Studio successor, the relay also
checks the retained preceding IDR for a genuine AAC packet in the next
unoccupied output slot. If the standby still holds the picture already
on air, the relay suppresses that picture and checks both its audio
and the preceding group. It only uses audio from the same show within
two ticks that rounds to the next access unit. The preceding packet
may trail the IDR timestamp by at most four audio units. The relay can
recover two consecutive units before the selected IDR. It reports the
count in `recovered_audio_units` and sets
`audio_from_previous_idr=true` when it uses this packet. It never
fabricates a sample for this repair. Missing source packets can still leave an interval
of two AAC frames. The existing silence policy applies to larger gaps.

Inspect `cadence_splice`, `discarded_video_tail`, `queued_video_replay`
and `audio_phase_ms` on `failover`. They report the selected policy,
pictures abandoned at the cut, standby pictures awaiting completion
and the AAC adjustment available at event time.
An adjustment made after replay is absent from that snapshot. Check
decoded PTS separately from packet DTS and wall-clock delivery.

### Optional planned change

A local publisher may send RTMP type 18 AMF0 values `"onTheseus"` and
an object with `action`, a nonempty string `commit_id` (up to 128 bytes)
and, for `prepare`, the active numeric `parent` epoch. Send `prepare`
before the first IDR. Wait for `generation_prepared` and
`generation_ready` for that connection's epoch. Send `commit` or `abort`
with the same identifier on that socket. Commit requires a fresh GOP and
the same active parent. Abort retires the candidate. A planned candidate
cannot displace automatic standby while waiting. The control messages
stay local. This is an in-memory protocol and has no persistent replay
ledger or cross-process transaction with other services.

## Check locally

```sh
go test -count=1 ./theseus
go vet ./theseus
THESEUS_FFMPEG_TEST=1 go test -count=1 -v ./theseus
```

PowerShell uses `$env:THESEUS_FFMPEG_TEST='1'` before the last command.
`relay_test.go` covers the deterministic state machine. `reorder_test.go`
checks 90 IPBB cuts, presentation drift, timestamp wrap, queue limits,
watchdog recovery and AAC phase at both sample rates. `wire_test.go`
includes credential helpers, rejection cases and 100 handoffs across
one loopback RTMPS session. `egress_test.go` pairs loopback RTMPS and RTMP,
delays a handshake, cuts the primary, discards a publish acknowledgment
and stalls a reader. Separate checks exercise both queue limits.
By default these packets are structural test
data. The optional suite generates a tiny encoded fixture for the 100
handoffs and decodes the captured sequence. `ffmpeg_test.go` also runs
two independent FFmpeg encoders, stops them in turn, probes timestamps
and checks decoded colors at a third FFmpeg process. A separate encoded
IPBB fixture cuts after a P picture, after one B picture and after the
completed group. It verifies decoded picture count, B pictures and PTS
intervals. Predictive and all-IDR fixtures also exercise the optional
cadence policy. The suite requires FFmpeg with libx264 and ffprobe on PATH.

Set THESEUS_ENDURANCE_TEST=1 to add 500 authenticated producer
handoffs on a single local RTMPS publication. The test decodes the
captured stream and checks for cumulative video clock drift. The
producers send encoded samples in bursts, without real-time pacing.

These tests do not qualify long shows, VOD, public ingest or provider
transcoding. The relay does not decode SPS timing, verify a promised
frame rate, retime B-frame composition offsets, synchronize separate
hosts, or survive loss of its own process or all downstream connections.
