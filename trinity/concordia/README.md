# Concordia

Concordia is a standalone Go executable. It records source identity, epochs,
access units, timing and losses in SQLite. Independent consumers read a
loopback MPEG-TS stream or retrieve stored frames by cursor. An external
process can launch the CLI and parse JSON. There is no identity provider,
application login, service registration or automatic network connection.

## Build and run

From the parent `trinity` directory, use Go 1.24 or newer.

```sh
go build -mod=readonly -o pulsar-concordia ./concordia
go test -mod=readonly -count=1 -v ./concordia
./pulsar-concordia interfaces
./pulsar-concordia --db show.db relay-rtmp --name cam-07 --port 19350 --egress-port 19400 --audio --seconds 60
```

Publish to `rtmp://127.0.0.1:19350/live/cam-07`. Connect the primary and
standby readers to `tcp://127.0.0.1:19400` before publishing. The same
arguments apply to `relay-srt` with a caller sending TS over SRT. Use
`ingest-rtmp` or `ingest-srt` without `--egress-port` to record only.
The gateways spawn a local FFmpeg process in stream-copy mode, selected
with `--ffmpeg` or `CONCORDIA_FFMPEG`. SRT needs a libsrt-enabled build.
FFmpeg probing can buffer input. `--low-latency` can discard initial frames.

For a file or pipe, `ingest-ts` and `relay-ts` parse TS directly. The
following relay waits for two readers before consuming a finite file.
For the final lookup, substitute a retained epoch and exact media time.
The example assumes a new source with its first video sample at zero.

```sh
./pulsar-concordia --db show.db relay-ts --input camera.ts --codec hevc --name cam-08 --egress-port 19401 --wait-clients 2 --seconds 60
./pulsar-concordia --db show.db sources
./pulsar-concordia --db show.db inspect --name cam-08
./pulsar-concordia --db show.db audit --name cam-08
./pulsar-concordia --db show.db frame --name cam-08 --epoch 0 --essence video --media-time-us 0
```

`--input -` selects stdin. `frame` returns the exact cursor, SHA-256,
base64 payload, format hash and timestamps. Commands return JSON on stdout,
errors on stderr and a nonzero exit code on operational failure. Inspect
the audit fields even on a successful query. `--seconds` bounds ingestion,
including startup and the optional reader wait. Reader drain has a separate
budget of the same length. Use a single producer per logical source.
Use local storage with restricted permissions and sufficient free space.
`--max-frames` counts all retained video and audio samples per source.
`--max-bytes` caps their aggregate payload size. Both default to unlimited.
Gap metadata and SQLite file allocation are outside those quotas.

## Contracts and implementation

- `main.go` and `gateway.go` own flags, admission, transport lifetimes,
  timestamp normalization, drift and health. Width, height and fps are
  declarations. The default profile is 640×360 at 30 fps with H.264.
  `--audio` declares AAC at 48 kHz stereo. Actual ADTS cadence is parsed
  from each frame. Verify camera geometry and channel layout upstream.
- `transport.go` accepts one compact MPEG-TS program, Annex B H.264 or HEVC
  video with one access unit per PES and optional ADTS AAC. It unwraps
  90 kHz timestamps and tracks decode order across B frames. It rejects
  mismatched H.264/HEVC PMTs, limits PES buffers to 4 MiB and remuxes
  stored payloads with PAT, PMT, PCR and PTS/DTS. Encoders should repeat
  parameter sets at random access points. The parser does not decode video.
- `schema.sql` and `store.go` preserve the original SQLite tables, migrate
  video-only keys, and persist sequence watermarks. Reconnects and format
  changes retain the source ID. A transaction covers the sample, its
  discontinuity and any evictions. WAL with synchronous NORMAL targets
  process restart. A power failure can lose recent transactions.
- `audit.go` compares missing sequence intervals against the union of
  positioned claims for the same source, epoch and essence. It includes
  missing prefixes and tails up to the durable watermark. Aggregate
  drops cannot explain a specific hole. `integrity_ok` covers unexplained
  holes, duplicate sequences and hash failures. Always inspect gaps,
  reported losses, unknown discontinuities and per-reader join drops.
  A clean store cannot establish that the camera sent every frame.
- `relay.go` uses separate TCP writers, cursors and muxers, a two-second
  write deadline and one monotonic playout anchor per epoch. By default
  up to eight readers join at the next H.264 IDR or HEVC BLA/IDR/CRA.
  Epoch transitions reset the join threshold before timestamp filtering.
  `--start-at live` skips keyframe gating. `--start-at beginning` reads
  retained rows from the beginning and assumes a single compatible format.
  Slow readers can fall behind retention. Check sent counts and drain
  status separately for each reader. Latency uses the last 20,000 samples.

RTMP has no application authentication. Keep the default loopback binding
or provide a trusted network and explicit `--allow-remote`. Remote SRT
requires `CONCORDIA_SRT_PASSPHRASE`. It is omitted from database and reports
but the local FFmpeg argument list can expose it. TS output stays loopback.

## Software clocks and optional interfaces

`interfaces.json` and `include/concordia/interfaces.hpp` describe the
hardware boundaries. `hardware.go` dispatches the following explicit tools.

- `ptp-master` and `ptp-slave` use the PTPv2 event port and the following
  general port. For a local test run the master on `--bind 127.0.0.2`
  and the slave on `--bind 127.0.0.1`, both with `--port 30319 --domain 127`.
  `ptp.go` uses user-space timestamps and adjusts a private virtual clock.
  It never steps the system clock. No PHC or hardware lock is asserted.
- `st2110-sdp`, `st2110-send` and `st2110-receive` use `--bind` as the
  destination or receive address and `--port` as the UDP port. The sender
  reads packed progressive 4:2:2 pgroups from `--input`. Set `--depth 8`
  or `--depth 10`. Reception requires `--db` and `--name`. `st2110.go`
  reassembles RFC 4175 by pixel offset with a four-frame window and an
  8 MiB frame limit. Timestamps use the local wall clock as the reference
  for wrap recovery. The separate PTP command does not discipline it.
  Clock lock is reported false. No ST 2022-7, NMOS or SDI driver is included.
- `ndi-list` and `ndi-probe` require `--allow-remote` for LAN discovery.
  `ndi.go` and the platform loaders use an operator-installed 64-bit
  [NDI runtime](https://ndi.video/) via `CONCORDIA_NDI_LIB` (absolute path)
  or one of `NDI_RUNTIME_DIR_V6` and `NDI_RUNTIME_DIR_V5`. The probe
  creates a sender and receiver.
  An optional database retains up to 30 received video samples. No NDI
  SDK is bundled. Hardware interoperability remains unverified.

The Go tests include actual TCP and UDP loopback. The codec decode test
requires FFmpeg with libx264 and libx265 and skips when FFmpeg is absent.
Optional Python harnesses under `scripts/` launch the executable specified
by `PULSAR_CONCORDIA` or found on PATH. The `interfaces` command reports
descriptors. Check devices separately. The C++ hardware factories in
[interfaces.hpp](include/concordia/interfaces.hpp) return null with the
missing requirements. Use the Go commands above to exercise the software
transports and the optional NDI runtime.
