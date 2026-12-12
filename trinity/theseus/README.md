# Theseus

Theseus is an optional standalone Go service. Authenticated local H.264/AAC
producers can come and go while one downstream RTMP or RTMPS publication
remains open. The service has no built-in identity provider and uses the Go
standard library. It does not start with the renderer.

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
publication, and 0 indicates orderly shutdown. Interrupt or SIGTERM stops
the circuit. Theseus never retries an ambiguous downstream publish.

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
  not proof of identical source frames. `legacy-replay` starts the GOP
  one observed video interval after the last video DTS (33 ms initially),
  past the audio watermark. It can add a GOP of latency.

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
`relay_test.go` covers the deterministic state machine. `wire_test.go`
includes credential helpers, rejection cases and 100 handoffs across
one loopback RTMPS session. By default these packets are structural test
data. The optional suite generates a tiny encoded fixture for the 100
handoffs and decodes the captured sequence. `ffmpeg_test.go` also runs
two independent FFmpeg encoders, stops them in turn, probes timestamps
and checks decoded colors at a third FFmpeg process. It requires FFmpeg
with libx264 and ffprobe on PATH.

With reordered H.264, the relay translates the incoming GOP and its audio
together. It preserves signed composition offsets and reserves the last
observed frame interval beyond the previous presentation timestamp.
Inspect the failover event and decoded timestamps for gaps. This operation
can add delay and does not guarantee a frame-perfect splice.

Set THESEUS_ENDURANCE_TEST=1 to add 500 authenticated producer
handoffs on a single local RTMPS publication. The test decodes the
captured stream and checks for cumulative video clock drift. The
producers send encoded samples in bursts, without real-time pacing.

These tests do not qualify long shows, VOD, public ingest or provider
transcoding. The relay does not decode SPS timing, verify a promised
frame rate, retime B-frame composition offsets, synchronize separate
hosts, or survive loss of its own process or downstream connection.
