# Trinity in Pulsar

Pulsar can run alone. Trinity adds two optional processes and an engine
module. A supervisor can start and stop each process independently. No
vendor account, SDK or identity service is required. Keep the publisher
and source relay alive when replacing a renderer.

| Responsibility | Entry point | What to check |
| --- | --- | --- |
| [Concordia](concordia/README.md) | `pulsar-concordia` | Source, epoch, sequence, sample hashes, reader counts and unexplained gaps |
| [Continuum](continuum/README.md) | `pulsar-continuum` plugin and `continuum_tool` | Committed intent, engine frame, journal chain and dropped events |
| [Theseus](theseus/README.md) | `pulsar-theseus` | Compatible AVC/AAC configuration, promoted epoch and decoded receiver timestamps |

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

Use `--encoder x264` for software encoding. The script imports the
dual-lane probe and needs the Python websockets package. Automatic
supervision, cross-host clock discipline, hardware routing and replay of a
whole production from its edit list remain outside this test.
