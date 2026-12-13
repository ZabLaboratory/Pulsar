# Trinity components and handoff tests

Start with the [Trinity handbook](../docs/trinity/README.md) for the
standalone build, a local rehearsal and the connection to Pulsar.
The root CMake target `pulsar-trinity` also builds the
[engine module](../plugins/pulsar-continuum/README.md) against the patched
OBS build. Keep executables and plugins from the same build together.

## Find the contract

| Component | Owner of the behavior |
| --- | --- |
| [Studio](studio/README.md) | Show manifest, cues, files, live gateways, timing and Windows renderer pipes |
| [Cell](cell/README.md) | Binary requests, frame receipts, journal barriers and verified reconstruction |
| [Twin](twin/README.md) | Mirrored execution, promotion, catch-up and divergence |
| [Mixer](mixer/README.md) | Program and Preview buses, keyers, tally, multiview and audio gains |
| [Scanlines](scanlines/README.md) | Lossless row packing for gateways, cells and renderer input |
| [Concordia](concordia/README.md) | Encoded samples, SQLite, gaps and independent relay readers |
| [Frame registry](concordia/frames/README.md) | Decoded samples, clock mapping, selection and eviction |
| [Continuum](continuum/README.md) | Journal integrity, retained-input salvage, the POSIX writer and [interactive timelines](../docs/trinity/continuum-replay.md) driven by a host connector |
| [Theseus](theseus/README.md) | Authenticated ingest, standby eligibility, timestamp handling and downstream publication |

## Rehearse on Windows

Use a disposable local runtime. [The probe](windows_e2e.py) deliberately
kills its primary renderer. It creates private configuration, credentials
and media. Keep the output directories private and outside version control.
Run from the repository root with Python 3.10+, `websockets`, FFmpeg and ffprobe
on PATH. Set `$bin` to the extracted bundle's `bin/64bit` directory and
`$work` to an existing private parent. Each child path must be new.
Use `--encoder x264` for software encoding or `nvenc` with a compatible GPU.

```powershell
python -B trinity/windows_e2e.py $bin "$work/relay" --encoder nvenc
python -B trinity/windows_e2e.py $bin "$work/studio" --studio --encoder nvenc --rotations 2 --hold 3
```

Check each exit code. The probe prints measurements before all checks
have finished. Preserve `received.flv`, `publisher.log`, the worker
journals and the final measurements together.

- **Relay** uses a 640 × 360, 30 fps TS fixture. Two Pulsar readers
  share a Concordia feed. Check the peak reader count, unexplained
  holes, ordered publisher epochs, fallback color and decoded timestamps.
- **Studio** uses eight synthetic 1920 × 1080 sources at 60 fps, two
  keys, multiview, a dissolve and Program audio. Each rotation stops and
  restarts streams for two handoffs before the forced renderer loss.
  Both cells must agree and the surviving renderer must drain without
  underruns. Check for `alignment=studio-tick`, consecutive decoded
  markers, 16–17 ms video intervals and audio and video spans within
  66 ms. The decoded interval covers part of the show.
- **Source load** defaults to looping files with a 192 MiB clip budget.
  Use `--preload-mib 0` for streamed files. The file marker wraps every
  16 frames and cannot detect a lost whole cycle alone. Use `--gateways`
  for eight loopback TCP producers with a 16-bit marker. This requires
  Go. Vary `--bands` to change the number of literal rows on seven
  inputs. Run the [ingest checks](studio/README.md#lossless-graphics-at-1080p60)
  at the intended density before retaining media.

## Lose a destination, a mixer and a renderer

The following 105-second show requires at least one minute of decoded
Program. It retains the gateway inputs for reconstruction. Size the
volume first. Eight uncompressed BGRA feeds at this rate approach 4 GB/s.
The two-frame commit lead adds about 33 ms ahead of renderer buffering.
The two-frame renderer prime leaves little tolerance for late data.

```powershell
python -B trinity/windows_e2e.py $bin "$work/drill" --studio --encoder nvenc --gateways --commit-lead 2 --prime-frames 2 --rotations 3 --hold 51 --failure-drill --retain --studio-out "$work/mix"
```

The drill confirms two local publications, drops the first destination,
stops cell zero and checks for a switch and degraded operation. It then
exercises the encoder handoffs and kills the primary renderer. Verify the
survivor's complete journal and the interrupted worker's complete prefix.
The second receiver must also pass the AAC interval and continuous tone
checks. A single surviving cell leaves no safety margin for another loss.

## Reconstruct the same show

Keep the original duration, source mode and positive commit lead. Use
fresh directories and the surviving worker's journal. The gateway replay
reads retained packets without starting producers or issuing new cues.

```powershell
python -B trinity/windows_e2e.py $bin "$work/replay" --studio --encoder nvenc --gateways --commit-lead 2 --prime-frames 2 --rotations 3 --hold 51 --restore "$work/mix/workers/worker-1-1.journal" --restore-inputs "$work/mix/inputs.pcf" --studio-out "$work/rebuilt"
```

For file runs, omit `--gateways` and `--restore-inputs` and match the
original preload settings. The probe compares receipts with the source
and both new journals and checks the new receiver recording. Use
[offline salvage](continuum/README.md) for a torn recording. A recovered
prefix cannot establish which frames aired. These rehearsals cover one
host and synthetic inputs. Physical cameras, independent hosts, display
timing and public distribution need separate measurements.
