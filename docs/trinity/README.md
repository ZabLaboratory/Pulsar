# Trinity in Pulsar

Trinity brings together Concordia for source distribution, Continuum for
journals and replay, and Theseus for publication and encoder handoff.
Studio, cells and Twin provide mixing and supervised execution. A local
host can launch the tools directly and own their process lifetimes,
private storage and credentials. A Pulsar renderer is controlled over
[authenticated WebSocket](../PROTOCOL.md). The standalone tools also work
outside Prism. See [the architecture](../ARCHITECTURE.md#trinity-media-paths)
for the media paths and their process boundaries.

## Choose a path

| Goal | Start here | What to check |
| --- | --- | --- |
| Share one encoded feed | [Concordia](../../trinity/concordia/README.md) records access units in SQLite and serves independent loopback MPEG-TS readers. | Match source ID, epoch, essence and sequence. Inspect gaps and each reader's drain status. |
| Mix a show | [Studio](../../trinity/studio/README.md) feeds one [cell](../../trinity/cell/README.md) or a pair supervised by [Twin](../../trinity/twin/README.md). | Compare each receipt with the selected source cursors, tally, Program image and audio. |
| Rehearse a different input | [Continuum interactive replay](continuum-replay.md) forks a sealed control track and requests simulation and rendering from a connector. | Match the profile and basis. Check the original and variant inputs, states and frames. |
| Reconstruct a mix | [Continuum salvage and cell restore](../../trinity/continuum/README.md#recover-retained-inputs-after-an-interruption) rebuild a matching retained prefix. | Verify the retained packet and journal pairing, route and frame digest. |
| Trace a scene change | The [Continuum module](../../plugins/pulsar-continuum/README.md) records engine events. The [journal tool](../../trinity/continuum/README.md) verifies closed chains. | Match the command and intent to the committed scene, frame and presentation time. Check dropped events. |
| Replace an encoder | [Theseus](../../trinity/theseus/README.md) accepts local H.264/AAC contributions and publishes to one or two RTMP(S) destinations. | Check the promoted epoch and decode each receiver across the cut. |

The encoded relay and the cell's [decoded frame registry](../../trinity/concordia/frames/README.md)
serve different consumers. Studio accepts files or local gateways carrying
BGRA and 48 kHz stereo PCM. A gateway must decode and clock an encoded feed
before supplying it to Studio. Each cell mixes up to eight inputs with two
keys, a Cut or dissolve, independent audio gains and optional multiview.

## Change an input in replay

Use the [interactive race exercise](continuum-replay.md#try-a-decision-at-eight-seconds)
for a standalone controller. Open the original track, seek to a time, fork
at an order, change its input and resimulate. A render-capable connector
can draw the selected state. Compare the original with the variant and
save the edits as a separate plan.

For LSML scenes, the replay host can declare the `lsml-lsdp/1` profile.
[Vector Cup in Orion](https://github.com/ZabLaboratory/Orion/tree/main/cmd/vector-cup)
implements this connector with Blue 5 physics, a private native LSDP
receiver and Solar/Vision rendering. The Pulsar tool owns the timeline.
The Orion connector owns the simulation inputs, state projections and
rendering requests. Consult the [architecture](../ARCHITECTURE.md#interactive-replay-and-connector-ownership)
to see the receipts at each boundary.

## Run without a renderer

From the repository root, use CMake 3.28 or newer, a C++17 toolchain and
Go 1.24 or newer. Install Python before configuring to include the cell
integration and salvage tests. FFmpeg enables additional codec checks.

```sh
cmake -S trinity -B build/trinity -DCMAKE_BUILD_TYPE=Release
cmake --build build/trinity --config Release
ctest --test-dir build/trinity -C Release --output-on-failure
```

Look for the executables in `build/trinity/bin`. Follow the
[two-input rehearsal](../../trinity/studio/README.md#rehearse-a-show)
to generate media and run a five-second show. At tick 60 the picture
blends both cameras. At 61 the second camera fills Program. Twin changes
the primary cell at 90 without changing the route. Verify 150 records
in each cell journal, then check the timing counters separately.

## Connect a Windows renderer

1. Use a [full Pulsar build](../DEVELOPMENT.md) with
   `PULSAR_BUILD_TRINITY=ON` (the default). The standalone build above
   omits the engine and its module.
2. Before starting each renderer, assign a distinct private
   `PULSAR_STUDIO_PIPE` ID. For engine event capture, set a separate
   `PULSAR_CONTINUUM_JOURNAL` file per renderer in a writable directory.
   Isolate state and control ports too.
3. Create one `pulsar_studio` input with empty settings in a dedicated
   Program scene per renderer. Match Studio's dimensions and integer FPS.
   Start Studio with `--pace --pipes ID_A,ID_B` or a single ID. Check
   `received`, `submitted`, `selections` and `underruns` after drain.
4. For a publication handoff, start the receivers and Theseus before
   enabling the encoders. Supply distinct destination keys and a local
   token over a private pipe or helper. Wait for each `egress_published`
   event and `ingest_listening`. Publish matching streams with the local
   token. Wait for `standby_ready` before taking a producer offline.
   Follow the [handoff rehearsal](../../trinity/README.md) for a disposable test.

## Decide what reached Program

A controller can admit an intent and prepare Preview. Pulsar owns
`TakeCommitted`. An observed scene change can also occur outside that
command path. For a commanded Take, match the `kind=take_committed`
marker to the intent. Studio cue ticks and cell journals describe the
upstream mix. A renderer journal describes engine events. Neither proves
which pictures and audio reached a viewer.

On a fault, keep the source relay and publisher alive where possible.
Check Twin for `degraded` or `divergence`, Studio for `engine_lost`, and
Theseus for `failover`, `filler_started` or `egress_failed`. Verify
picture identity, cadence and audio at each surviving receiver. Preserve
closed journals, manifests and retained inputs before [reconstruction](../../trinity/continuum/README.md#recover-retained-inputs-after-an-interruption).
Reconcile an uncertain downstream publish before restarting it.

Two workers on one machine still share the host, storage and power.
Loopback tests cannot qualify physical devices, cross-host timing or
public delivery. Use the [operations guide](../OPERATIONS.md) for
runtime checks and [component guides](../../trinity/README.md) for
the failure drills.

[Back to the Pulsar handbook](../README.md)
