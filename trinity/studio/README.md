# Pulsar Studio

Studio is the native Go show driver. It reads a manifest, accepts optional
frame-addressed cues and runs the adjacent C++ cell or a supervised pair.
The CLI is independent of any desktop, account or identity provider.

## Rehearse a show

Use a private working directory and a new output directory for each run.
The following example uses FFmpeg only to create two short rehearsal clips.
Run from a private copy of the standalone build's `bin` directory.
Allow about 280 MB for the raw outputs. The visual check uses ffplay.

```powershell
ffmpeg -v error -f lavfi -i "color=red:s=640x360:r=30" -frames:v 1 -pix_fmt bgra -f rawvideo red.bgra
ffmpeg -v error -f lavfi -i "color=green:s=640x360:r=30" -frames:v 1 -pix_fmt bgra -f rawvideo green.bgra
ffmpeg -v error -f lavfi -i "sine=frequency=600:sample_rate=48000" -t 1 -ac 2 -f s16le tone.raw
```

Save this manifest as `show.json` beside the clips. Indices start at zero.

```json
{
  "Width":640, "Height":360, "FPS":30, "Frames":150,
  "Ring":3, "AgeMS":80, "Multiview":true,
  "Sources":[
    {"Name":"wide","Video":"red.bgra","Audio":"tone.raw","Loop":true},
    {"Name":"close","Video":"green.bgra","Audio":"tone.raw","Loop":true}
  ],
  "Cues":[
    {"At":0, "Program":0,"Preview":1,"Keys":[-1,-1],"Gains":[800,0]},
    {"At":60,"Program":0,"Preview":1,"Mix":500,"Keys":[-1,-1],"Gains":[400,400]},
    {"At":61,"Program":1,"Preview":0,"Keys":[-1,-1],"Gains":[0,800]}
  ]
}
```

```powershell
.\pulsar-studio.exe --show show.json --out run001 --twin --switch-at 90 --pace
.\continuum_tool.exe verify run001/workers/worker-0-1.journal
.\continuum_tool.exe verify run001/workers/worker-1-1.journal
ffplay -f rawvideo -video_size 640x360 -pixel_format bgra -framerate 30 run001/program.bgra
```

Check each exit status. Both journals should report `count=150` and
`torn_tail=0`. Expect red through frame 59, a half mix at 60 and green
from 61 through 149. Twin reports `switched` at 90. The route stays
green through that promotion. Check the 150 lines of `frames.ndjson`
and the 960,000 bytes of `audio.s16le`. For a paced run, inspect
`over_budget`, `missed_playout`, `underruns`, `unexpected_missing`
and `cursor_errors` even on exit zero. This example leaves strict
timing enforcement off.

To check reconstruction, save a copy of the manifest as
`rebuild-show.json` beside the original. Remove the entire `Cues` property
and its preceding comma. Keep the two sources and the original media.

```powershell
.\pulsar-studio.exe --show rebuild-show.json --out rebuild --restore run001/workers/worker-1-1.journal
.\continuum_tool.exe verify rebuild/studio.journal
foreach ($file in 'program.bgra', 'audio.s16le', 'multiview.bgra') {
    if ((Get-FileHash "run001/$file").Hash -ne (Get-FileHash "rebuild/$file").Hash) {
        throw "$file differs after reconstruction"
    }
}
```

Check for 150 complete journal records and identical media hashes.
Journal hashes may differ because each run records its own wall time.
This single-cell replay runs without pacing.

## Prepare files and cues

Source paths are relative to the manifest. Each file provides tightly packed BGRA
or interleaved stereo signed 16-bit little-endian samples at 48 kHz. Looping
rewinds each file separately at a complete block boundary. A partial block
fails the run. Set `Epoch` and nonnegative `OffsetNS` per source as needed.
The driver timestamps tick i at floor(i × 10⁹ / FPS) ns. OffsetNS adds a
constant shift into show time. Gateways must convert device clocks and
resample audio before using this interface. The [cell protocol](../cell/README.md)
also accepts per-source rational clock maps and sparse updates.

Supply 1–8 inputs and a full initial cue. The two key slots use straight
alpha and -1 disables a slot. One gain per input controls stereo independently.
Mix and gains use thousandths. Each cue replaces all controls at its tick.
Send intermediate Mix values at successive ticks for a smooth dissolve.
With `--control`, keep just the initial cue in the file and write strictly
increasing future cue objects to stdin, one JSON object per line. Schedule
ahead of the frame shown in `frames.ndjson`. Include the playout buffer
and control transit time in the lead. At 60 fps with 16 frames queued,
the rehearsal starts a dissolve 25 ticks ahead. A malformed or late command
ends the run. End of control input holds the last state.

## Live inputs and loss

Replace the Video, Audio and Loop fields of an input with
`"Live":"127.0.0.1:19001"` and run with `--pace`. A trusted gateway listens
on that local IPv4 endpoint before Studio starts. It sends a continuous
stream of unsigned 64-bit little-endian show ticks followed by one complete
BGRA image and exactly 48000 / FPS stereo samples per channel. Each source
has its own connection and three receive buffers in the default mode. Send tick zero first,
then strictly increasing ticks. Prime the gateways together and stay one
or two ticks ahead. Only local endpoints are accepted. There is no network
authentication or device discovery on this private link.

The first sample must be ready within the startup deadline. Subsequent
late samples are discarded. A missing tick inserts a gap on that source,
with black video, silent audio and bypassed keys when selected. A future
sample remains pending. After an invalid sequence, partial frame, timeout
or disconnect, the reader reconnects with a 25–500 ms backoff. A returning
gateway must keep the original show clock. Studio ignores stale samples
and keeps already queued complete frames. Observe the missing bit mask
and the selected source cursors on every receipt.

## Lossless graphics at 1080p60

Use `--strict-60` for acceptance runs. It enables pacing and rejects any
canvas other than 1920 × 1080 at 60 fps before creating the output directory.
Studio drains the show and writes the summary before returning failure for
any active work over 16.67 ms, late delivery, queue underrun or unexpected
missing source. The driver also verifies each active cursor's epoch,
sequence and timestamps. The first due tick is the first integer show
timestamp at or after the offset. Every subsequent tick requires the
next sample without repetition or skip. A near-boundary clock offset
that alternates between two source delays fails this test. The separate receiver test checks the actual encoded pictures.

Use `--rows` for graphics with equal adjacent scanlines. The driver
can pack file or raw gateway input. A native [gateway](../scanlines/README.md)
can also send packed video by setting `"LiveRows":true` on that Live source.
Other sources may still send ordinary BGRA. This requires agreement before
connecting. A malformed plane ends that connection. Subsequent reconnects
keep the show clock and gap rules.

The driver primes the workers, then waits up to eight intervals to fill
the initial live queues. At 1080p60 each queue holds eight complete frames
including tick zero. A gateway may stay up to seven frames ahead. No
prefill waits occur once the clock starts. The file buffer remains disabled
with live inputs. The clock and pipe writers request MMCSS Playback via the shared
`internal/playback` helper. On Windows,
paced row mode requests above-normal priority within Studio and the mix
processes. Studio restores its previous class on exit.

The two workers still select sources, mix, hash their own outputs and
flush their own journals. A verified packet may travel on the PSR5 engine
pipe. Raw file outputs keep their usual layout. Retained PCF5R packets
contain every scanline needed for direct replay. Clip preloading can
prepare packed frames. Omit `--reuse-mib` in this mode. Distinct scanlines
can still cost a full frame and a bitmap. Budget for the uncompressed
case and measure the actual source workload.

Run these from the repository root with fresh output directories. Compare
the receipts as well as work times. Each input sends the same synthetic
pictures and PCM in both tests.

```powershell
python -B trinity/probe_gateways.py <bin> <raw-dir> --sources 8
python -B trinity/probe_gateways.py <bin> <packed-dir> --sources 8 --wire-rows
```

Add `--bands 1080 --commit-lead 2` to the packed test to force every
line of each source to be literal. The default chart has only two
literal rows. The reported density describes this chart. Measure camera
content separately. For large inputs Studio selects the tick on the show thread,
copies independently owned packets of at least 1 MiB concurrently and
joins all copies before handing the input to Twin. No late source can
retroactively replace a missing sample. Qualify against the highest
planned density. Reject a profile on a single missed deadline or gap.

## Journal timing at 1080p60

Try `--commit-lead 2` for a paced Windows show with `--rows --twin`.
The default is synchronous. A lead of 1–10 frames adds that many periods
to the output schedule. Ten frames cost 166.67 ms at 60 fps, before
the renderer queues and encoding. The source clock and cue indices stay
unchanged. This mode requires the Windows mapping and excludes the file
playout buffer. The show must be longer than the lead.

Each cell can prepare the next image while its own journal writer flushes
earlier records. A group can contain multiple entries already waiting.
A single flush makes that group eligible. Studio keeps the media private
until the workers confirm the release index. A failure during a flush
prevents that worker from confirming its pending frames. Twin can continue
with a healthy worker. On recovery it checks the outstanding replies before
admission. The final releases are individually confirmed. A crash can
leave prepared frames in a journal beyond the last delivery. Use the
receiver and delivery records to establish which frames aired.

The queue reserves lead + 1 private output slots, bounded to 256 MiB.
The mapped input ring also grows by the lead and remains capped at 1 GiB.
In strict mode every preparation must finish within one period of its
input tick. Every delivery must finish within one period of the delayed
schedule. The usual active-work check still applies. Read `commit_lead`,
`preparation_misses` and `max_preparation_ns` alongside the output counters.
Slow storage beyond the available lead still fails the test.

## File playout at 1080p60

Use a 1920 × 1080 canvas, 60 fps and 800 stereo pairs per frame. Run
the [Windows rehearsal](../README.md#rehearse-on-windows) with two matching encoders.
The small manifest above illustrates syntax only.

- `--preload-mib 192` snapshots complete looping video files in manifest
  order. The shared budget accepts 1–256 MiB and at most 4,096 pictures.
  A file that does not fit remains streamed. At least one file must fit.
  Studio writes `clips.bgra` and each cell verifies its content by hash.
  PCM stays inline and follows its own loop.
- `--reuse-mib 256` allows each cell to cache up to 64 previously rendered
  scenes within 256 MiB of media. It requires preloading. The key covers
  all selected immutable pictures, both buses, mix and key slots. The cell
  remixes audio on every tick. Camera and streamed pictures bypass reuse.
  In shared-memory mode with all files preloaded and `--discard`,
  Studio also uses that budget for up to 64 previously verified Program
  and PCM snapshots. `verified_reuse` counts immutable snapshots selected
  by the full media digest in the current receipt. Eviction never mutates
  an outstanding frame. Queue and writer references can outlive eviction.
- `--pace --buffer 16` queues 2–16 verified frames before starting the
  file playout clock. The queue is capped at 256 MiB and disallows live
  gateways. This adds startup time and a control lead of up to 267 ms
  at 60 fps, before engine and encoder latency. The queue never drops a
  late tick. Inspect `missed_playout` and `underruns` even if the
  final count is correct.
- On Windows, the buffered playout clock, pipe writers and input readers
  request the MMCSS Playback class for their own threads. They fall back
  to normal scheduling if that service is unavailable.
- Each renderer has an independent writer. Eight snapshots cover the
  shared 100 ms deadline for queueing, header and payload at 60 Hz. Studio waits for one successful write per
  frame. Check each renderer's own received, submitted and underrun counts.
  For frame-aligned handoff use [Theseus](../theseus/README.md) with
  `--strict-contract --preserve-cadence` and the same fresh
  `PULSAR_STUDIO_CLOCK` on both all-IDR encoders.

## Engine and output

On Windows start each Pulsar instance with a distinct random
`PULSAR_STUDIO_PIPE` identifier of 16–48 ASCII letters, digits or
`._-` characters. Create one `pulsar_studio` input in a Program scene per
instance with empty input settings. Match resolution and FPS. Add
`--pace --pipes ID_A,ID_B` to Studio. One destination also works.
The first instance of each local pipe owns the endpoint. Connection must
succeed at startup. A failed or overdue write retires that renderer and
emits `engine_lost`. If both are gone Studio stops. The [Theseus publisher](../theseus/README.md)
operates downstream of the encoders. Keep its process alive across handoffs.

For packed 60 fps inputs, `PULSAR_STUDIO_PRIME_FRAMES` selects the
initial renderer queue depth from 2 through 8. An unset value keeps 8.
A malformed value disables this input. Two frames reduce the wait but
leave less tolerance for a late arrival. At drain, compare `selections`
to the submitted count. The renderer logs `queue_p95_ms` (rounded up)
and `queue_peak_us` from completion of each pipe read to the next
selection tick after submission. This interval excludes capture, journal
lead, encoding, distribution and display.

With `--twin --hot-failover`, a lost cell on shared inputs leaves a
single verified publisher and emits `degraded`. The remaining cell keeps
its durable confirmation obligations. Do not start a replacement against
a live shared ring. See [Twin](../twin/README.md) for private packet recovery.

- `frames.ndjson` records each frame receipt and processing time.
  For paced input, `wake_ns` and `ready_ns` measure the start of work and
  the verified response from the input deadline for this exact picture.
  They are zero without an input clock. With a commit lead the separate
  `delivery_ns` uses the later release time for the same picture. Use
  `--discard` to omit the raw Program, audio and multiview files.
- `--retain` also stores every input packet in `inputs.pcf`. Size storage
  before the run. Eight raw 1080p60 BGRA inputs alone use about 4 GB/s.
  Keep the matching clip catalog with any retained clip references.
  Neither this file nor the per-show journals rotate automatically.
- The [Twin supervisor](../twin/README.md) compares both replies and
  permits a planned promotion with `--switch-at`. Watch stderr for failure,
  recovery, degraded operation and divergence. The sliding replay window
  covers Ring + 1 requests plus the commit lead. Recovery can delay subsequent frames.
- Windows normally maps a private section, bounded to 1 GiB. It holds
  Ring + 2 input packets plus any commit lead and two output buffers. File prefetch adds one
  input slot for streamed images of at least 1 MiB if it fits. Frame tickets and
  receipts travel through Twin. Its replay budget covers those packets
  separately. Studio verifies a private copy against the agreed digest.
  `--portable` sends full media over pipes and counts all replay bytes
  against `--replay-mib`. Both modes require a trusted local host.
- A complete original journal and the original media are required to
  reconstruct a show. For files, remove Cues and use `--restore JOURNAL`
  without `--control`. A newly warmed worker journal covers only its own
  interval. Keep the complete original chain and source media separately.

## Reconstruct at 1080p60 on Windows

Run this command with a fresh destination and the original manifest with
Cues removed. The previous show must have used `--rows`.

```powershell
.\pulsar-studio.exe --show without-cues.json --out rebuilt --restore original/workers/worker-1-1.journal --twin --rows --commit-lead 10 --strict-60 --discard --preload-mib 192
```

For gateways, record the original show with `--rows --retain`. Replace
`--preload-mib 192` above with `--restore-inputs original/inputs.pcf`.
Studio uses the retained packets only. It never reconnects to the listed
addresses or opens the original clips. It bounds each read to the mapped
slot, checks the tick, format and final EOF, and passes the packet to both
cells. The journal supplies the route even if the packet contains a cue.
Every source and output digest must match. A real missing input remains
missing on reconstruction and fails strict qualification. The input file
can be large and is synced at orderly shutdown. It is not crash-proof.
For an offline check of retained packets, the direct cell command in
[the cell guide](../cell/README.md) remains available.

Both cells check the chain and length before answering the startup probe.
They write fresh journals and wait for durable confirmation before every
release, including the final ten frames. Only complete-prefix replacements
are eligible during reconstruction. See [Twin](../twin/README.md).
A later mismatch stops output. Discard partial files after a failure.
Reconstruction starts at frame zero and does not resume a live publisher.

With a commit lead, `receipts.go` writes the auxiliary `frames.ndjson`
trace on a separate goroutine. Up to 32 ordered lines may queue behind a
write. A full queue applies backpressure. Every line must drain before
sync and success. `max_async_receipt_write_ns` measures the longest such
write, outside the media cost. In other modes the trace stays synchronous.
`restoring` and `recorded_inputs` identify the input path in the summary.

The receipt log splits processing into input, cell response, local
verification and emission in nanoseconds. `elapsed_ns` adds processing
and emission, which can overlap across buffered frames. `over_budget`
counts sums above one frame period, including startup. `delivery_ns`
measures completion relative to the due time, or zero without pacing.
A missed playout exceeds one full period. A buffer underrun means the
verified frame was unavailable at its due time.

Run `go test ./studio` from the source Trinity directory for manifest,
control, hashing and gap checks. The integration script exercises all
three executables. The optional Windows hardware probe also checks the
encoder, promotion, journal, audio and decoded colors at a local receiver.
