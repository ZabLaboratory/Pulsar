# Trinity in Pulsar

Pulsar can run alone. Trinity adds optional native processes and an engine
module. A supervisor can start and stop each process independently. No
vendor account, SDK or identity service is required. Keep the publisher
and source relay alive when replacing a renderer.

| Responsibility | Entry point | What to check |
| --- | --- | --- |
| [Studio](studio/README.md) | `pulsar-studio` | Per-frame cues, eight files or local gateways, Program, audio and multiview |
| [Cell](cell/README.md) | `pulsar-cell` | Clock-mapped cursors, media hashes, tally and verified reconstruction |
| [Twin](twin/README.md) | `pulsar-twin` | Mirrored execution, promotion, checkpoint recovery and divergence |
| [Concordia](concordia/README.md) | `pulsar-concordia` | Source, epoch, sequence, sample hashes, reader counts and unexplained gaps |
| [Continuum](continuum/README.md) | `pulsar-continuum` plugin and `continuum_tool` | Committed intent, engine frame, journal chain and dropped events |
| [Theseus](theseus/README.md) | `pulsar-theseus` | Compatible AVC/AAC configuration, promoted epoch and decoded receiver timestamps |

## Run an eight-input show

Start with the [Studio rehearsal](studio/README.md). Each cell owns a
[Concordia frame registry](concordia/frames/README.md), a [mix/effects bank](mixer/README.md)
and an independent Continuum journal. On Windows the optional
`pulsar_studio` input feeds one or two renderers. Each encoder can publish
to the same Theseus listener. Keep show control, mirrored mixing and
downstream publication as separate failure domains.

## Build

The root CMake project enables `PULSAR_BUILD_TRINITY` by default. Install
Go 1.24 or newer in addition to the normal Pulsar prerequisites. Build
the patched OBS fork first. Build the default Pulsar target for a complete
runtime or `pulsar-trinity` to refresh these components in that runtime.
Both packaging scripts require them. For development without the engine
you can build the tools and library separately from the repository root.

```sh
cmake -S trinity -B build/trinity -DCMAKE_BUILD_TYPE=Release
cmake --build build/trinity --config Release
ctest --test-dir build/trinity -C Release --output-on-failure
```

Standalone tools land in `build/trinity/bin`. Production processes need
no Python. Optional probes use Python, FFmpeg and ffprobe. RTMP and SRT
ingest also need an external FFmpeg executable. See each component guide
for transport and device prerequisites.

## Rehearse a handoff

1. Start a private receiver, then Theseus with `--strict-contract`.
   Supply the destination key and a distinct local token by private pipe
   or a credential command. Keep them out of arguments and logs.
2. Start a Concordia TS relay with `--wait-clients 2`. Use the same
   loopback TCP source in two isolated Pulsar instances. Assign each a
   different state directory, control port and `PULSAR_CONTINUUM_JOURNAL`.
3. Publish H.264 and AAC from both workers to the local Theseus listener.
   Wait for the standby to have a usable keyframe. Stop the primary.
   Confirm the receiver sees the fallback scene and decodes audio.
4. Close the processes, verify both journals and inspect the relay audit.
   An intact chain cannot prove which pixels arrived. Check the recording.

On Windows the repository provides this destructive-to-its-own-workers
rehearsal. Use a new output directory. It creates local media and private
configuration. Keep those files out of source control.

```powershell
python trinity/windows_e2e.py <bundle>/bin/64bit <new-directory> --encoder nvenc
```

That command tests the small transport fixture. Use this separate
**1920 × 1080 at 60 fps** qualification for Studio.

```powershell
python trinity/windows_e2e.py <bundle>/bin/64bit <new-directory> --studio --encoder nvenc --rotations 2 --hold 3
```

Studio drives both renderers from a mirrored eight-input mix with two keys,
multiview, PCM and a live dissolve. The probe uses a 192 MiB clip budget,
the [lossless scanline mixer](scanlines/README.md), 16 verified file frames and
all-IDR encoding. Pass `--preload-mib 0` to test streamed files without
reuse. Four planned changes precede a forced primary exit. The two
mixing journals must cover every frame and the surviving input must
drain without underruns. The receiver decodes a shorter interval of the
show. Each picture must have the correct dimensions, a 16–17 ms step
after the first and a consecutive visible marker. Looped files use a
modulo-16 strip that cannot detect losses of whole cycles by itself.
The live test uses a 16-bit counter with a unique value for each input
picture in the show. Each handoff must match
the Studio clock. Both active work and delivery must stay within one
frame period, including the first tick. Preparation happens before tick
zero. An overrun, invalid cursor or empty input fails the rehearsal.

Add `--gateways` for eight TCP graphics sources instead of looped files.
This builds the test-only Go producer, changes colors and stripe position
on each tick and runs without the file playout queue. Each socket is
paced after its first eight frames. Use `--studio-out <new-directory>`
to test the actual show storage volume separately from the receiver.
By default both workers flush their journal before each reply.
For live or file runs, `--commit-lead 2` replaces the file buffer with
a 33.33 ms journal pipeline. A lead of ten costs 166.67 ms. Only durable media is released. The test
checks both the input preparation and the delayed output schedule.
A slow disk may
therefore break the deadline even on an idle encoder. Use `--rotations 3
--hold 51` for a 105-second show with a receiver segment longer than a
minute. This run fails if the decoded span is shorter than 60 seconds.
The audio and video spans must agree to within 66 ms. See [Studio](studio/README.md) for separate
ingestion checks using raw and packed versions of the same pixels.

To rehearse reconstruction, pass `--restore PATH_TO_CLOSED_WORKER_JOURNAL`
with the original run's `--rotations`, `--hold` and positive `--commit-lead`.
For the TCP case add `--retain` to the original `--gateways` run. In the
replay keep `--gateways` and replace `--retain` with
`--restore-inputs PATH_TO_INPUTS_PCF`. The probe starts no producers and sends
no new cues during this replay. It compares all receipts to the source journal
and both new journals, then checks the decoded markers, audio and handoffs.
Use new work and Studio output directories on every run.

### Rehearse a chain of failures on one Windows host

```powershell
python -B trinity/windows_e2e.py <bundle>/bin/64bit <new-directory> --studio --encoder nvenc --gateways --commit-lead 2 --prime-frames 2 --rotations 3 --hold 51 --failure-drill --retain --studio-out <empty-path>
```

The probe starts two independent loopback RTMP listeners, checks both
publications and disconnects the first. It then stops mixer zero, checks
the switch and the explicit degraded state, exercises the encoders and
kills the primary renderer. Only the surviving journal must be complete.
The interrupted journal must agree on every complete record. The probe
decodes the second receiver across the failures and checks audio, picture
identity, handoffs and timing. For a replay omit `--failure-drill`, use
the surviving journal and follow the reconstruction steps above.
Use [salvage](continuum/README.md) to recover a closed common prefix.
A recovered record alone cannot prove delivery.

Use `--bands N` with live gateways to vary the number of literal rows
on seven inputs. The eighth carries the visible sequence key. At high
density omit retention unless the volume has enough space. Eight raw
1080p60 inputs alone can require about 4 GB/s. Run the separate
[ingestion check](studio/README.md) at the planned density first.

The inputs are synthetic graphics. This does not qualify eight physical
capture devices, a second host or a public distribution network. Studio,
the host, power and the local publisher remain common failure points.
If the surviving cell fails, stop and recover from retained data. Restore
redundancy in a fresh session before relying on another failover.

Use `--encoder x264` for software encoding. The Studio probe selects
`ultrafast` for x264 and `p1` for NVENC. It never switches profiles during
a run. Studio checks `--strict-60` before reporting success. The script imports the
dual-lane probe and needs the Python websockets package. Cross-host clock discipline, hardware routing and replay of a
whole production from its edit list remain outside this test.
