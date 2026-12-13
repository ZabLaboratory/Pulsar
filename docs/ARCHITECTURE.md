# Pulsar architecture

Pulsar runs libobs in its own process. The host manages operator intent,
credentials and persistent state. Pulsar owns rendering, media time and the
observations that tell the host what actually happened. Start with the
[host lifecycle](PRISM-EMBEDDING.md) to launch a worker or the
[protocol](PROTOCOL.md) to inspect a running one.

Pulsar also ships [Trinity](trinity/README.md) for local production,
journal and recovery tools, encoder handoff and interactive replay.
A host can run these pieces alongside Pulsar or use the standalone tools
independently. The paths below have different clocks, inputs and receipts.

## Live Program

```text
Host application or service
    | authenticated obs-websocket v5
    v
Pulsar worker
    |  headless bootstrap + frontend callbacks + native modules
    |
    +-- live inputs and scene items --> physical lanes A and B
    |                                        |
    |                              role assignment at frame boundary
    |                                /                       \
    |                     Program view                   Preview view
    |                         |      \                         |
    |                   video encoder  Program return      Preview return
    |                         |
    +-- common audio --> AAC -+
                              |
                 streams, files and OBS replay buffer
```

The two returns carry video. Encoded outputs combine Program video and the
selected audio tracks. The [native component index](../plugins/README.md)
maps each operation to its CMake target, request owner and source files.

## Start a worker

1. Give each worker a distinct runtime identity and private directory.
   [Headless](../plugins/pulsar-headless/README.md) validates ownership,
   sets up logging, starts libobs and installs frontend callbacks before
   loading modules. The service uses Qt without an OBS Studio operator window.
2. The worker seeds the WebSocket configuration, checks the required streaming
   modules and listener, then finishes creating frontend resources. The
   Windows [bundle launcher](../packages/pulsar-bundle/src/spawn.ts) waits
   for `ready, idling` and reads the private configuration to connect.
   The separate `PULSAR_READY` line contains a secret. Keep raw stdout private.
3. After authentication, inspect `GetVersion`, `GetInputKindList` and the
   `pulsar` vendor's `GetCapabilities`. Query the effective encoder and check
   the actual input frames. A ready service can still lack a particular
   camera, hardware encoder, effect SDK or browser.

Use the [capture guide](architecture/capture-paths.md) to choose between a
physical source, a web page and layers that combine both. In particular,
the managed single-page replacement API can rebind Program immediately.

## Follow one switch

The [authority guide](architecture/switch-authority.md) defines the boundary
between the host's decision and Pulsar's execution. In a coordinated
Prism deployment, Orion admits the intent. For the
dual-lane path, the [frontend](../plugins/pulsar-frontend-stub/README.md)
owns `pulsar-scene-switch`. The WebSocket module transports requests and events.
The [patched core](LIBOBS-CHANGES.md) executes the queued view change.

| Stage | What to check | What remains to verify |
|---|---|---|
| Inspect | `GetState` identifies the runtime, physical roles and `program`, `preview` and `role_map` revisions. | Resolve the intended scene against the current Preview lane. |
| Prepare | `PreviewReady` reports a frame and presentation timestamp from the Preview mix. | Check content, framing, motion and candidate identity. Program still uses its committed root. |
| Take | `TakeCommitted` identifies the actual commit frame, timestamp, revisions and role map. | Read the changed pixels and matching audio at the required output. |
| Abort or timeout | A pending swap can be cancelled. A swap that already committed stays authoritative. | Reconcile the terminal outcome and role map before issuing another command. |

A Cut exchanges the roots of the main Program canvas and the auxiliary
Preview mix. The views, video objects and output bindings stay in place.
This lets shared sources remain active across role changes. After every
Take, resolve Preview again before applying edits. A freeze can leave the
committed image live while refusing new Takes.

Cut is the default. `PULSAR_DUAL_LANE_TRANSITIONS=1` enables the optional
Fade and Stinger path. The `pulsar-transitions` vendor manages configurable
media and Preview covers. A Preview cover and a same-lane replacement have
different completion conditions from a role exchange. Use the
[contracts](contracts/README.md) for request and result semantics.

## Trace audio and outputs

The frontend retains the [common Program audio route](contracts/program-audio.md)
across video switches.
Use `GetProgramAudioRoute` to compare source identity, mixer assignment,
output bindings and encoder-fed timestamps. A track's position in one output
can differ from its mixer index. Preview audio and audio-follow-video are
outside this route.

| Destination | Owner and check |
|---|---|
| Singleton stream, recording and replay | Frontend outputs expose effective state. Replay needs active encoders. Wait for a finalized file and decode the saved media. |
| Named streams and local files | [Multi-stream](../plugins/pulsar-multi-stream/README.md) shares frontend encoders. Check each destination individually and monitor subsequent failures. |
| Local video returns | Read Program and Preview separately. Confirm the intended instance, content and frame timing at the consumer. |
| Remote platform | Check ingest and playback independently. A local start or successful write cannot establish which image reached a viewer. |

For a missing or delayed picture, follow one known change from the source
through the mix, encoder, output queue and decoder. Track content timestamps
separately from packet arrival and display time. Use [operations](OPERATIONS.md)
for diagnosis and [status](STATUS.md) for the limits of available evidence.

## Trinity media paths

A host can launch Trinity's tools and configure their local interfaces. Each process owns its working state. The host
assigns private directories, endpoints and credentials. A Prism deployment
uses the same process boundary.

| Component | Data and ownership | Observe |
| --- | --- | --- |
| [Concordia](../trinity/concordia/README.md) | Records timestamped encoded access units, source identities and epochs in SQLite. Independent readers consume loopback MPEG-TS or read stored data by cursor. | Sequence gaps, source identity and each reader's drain. |
| [Continuum](../trinity/continuum/README.md) | Journals events and verifies ordered, hash-linked records. Its standalone tool can also recover retained inputs or run interactive replay with a controller. | A verified head, the records in scope and the relevant reconstruction or replay receipts. |
| [Theseus](../trinity/theseus/README.md) | Takes compatible local H.264/AAC contributions and maintains RTMP(S) publication across eligible encoder handoffs. | The promoted epoch and decoded output at each receiver. |
| [Studio](../trinity/studio/README.md), [cell](../trinity/cell/README.md) and [Twin](../trinity/twin/README.md) | Studio clocks decoded BGRA and PCM from files or gateways. A cell mixes Program and Preview. Twin supervises a mirrored pair on one host and compares their replies. | Source cursors, frame receipts, journal barriers and each output's picture and audio. |

On Windows, Studio can deliver timed frames and audio over private pipes
to the `pulsar_studio` input in the
[Continuum module](../plugins/pulsar-continuum/README.md). The Pulsar
worker then renders and encodes that source. Concordia's encoded relay
requires a decoder and a clocked gateway before feeding Studio. Theseus
receives encoded contributions, downstream of rendering and encoding.
Use the [Trinity rehearsal](trinity/README.md) to verify each handoff.

## Continuum data flows

| Goal | Inputs | Output and authority |
| --- | --- | --- |
| Trace execution | Engine events from the Continuum module and, where configured, controller markers through the POSIX writer. | A journal of observations and a verified chain. A commanded live switch is established by Pulsar's `TakeCommitted`. |
| Reconstruct a Studio mix | Retained input packets and their matching cell journal. | [Salvage and restore](../trinity/continuum/README.md#recover-retained-inputs-after-an-interruption) re-render the complete verified prefix with its original routes and source cursors. |
| Change a replayed decision | A sealed input track, an optional variant and a matching simulation or render connector. | [Interactive replay](trinity/continuum-replay.md) computes an alternative sequence and its receipts. The controller supplies the simulation and picture. |

The OBS replay buffer saves media from active encoders. Use a sealed
input track for edits that change later outcomes. A usable track binds
the initial state and its dependencies, including the simulation and
any assets required for reproduction.

### Interactive replay and connector ownership

Pulsar ships `continuum_tool` in both 5.0.1 Windows editions. A host runs
it as a separate process over private stdin and stdout. Continuum
validates the parent seal and profile basis, keeps the original read-only,
and owns the time cursor, fork, effective inputs and cached receipts.
The host can `seek`, `fork` and `override` an input. An edit invalidates
the affected variant suffix. `resimulate` and `render` ask the connector
to restore state by digest and answer the corresponding callbacks.
`compare` reads originals, effective orders and available receipts. A saved variant
is a sparse plan bound to the exact parent head.

```text
Sealed input track + optional variant
                   |
                   v
     Pulsar continuum_tool (timeline-v1)
                   |  step / draw
                   v
     Connector: restore, simulate, render
                   |
                   +--> state and frame digests back to Continuum
```

The `lsml-lsdp/1` profile lets a host explicitly attach a connector that
understands LSML and LSDP. The connector must declare the matching
profile, basis and capability. Continuum can report which connector it
needs and leaves the payload opaque. The same tool can use `generic/1`
with application-defined inputs.

[Vector Cup](https://github.com/ZabLaboratory/Orion/tree/main/cmd/vector-cup)
is the implemented example. In the player, change a driving input and
seek back or continue playback to see the revised race. Orion drives
Continuum, restores the requested race state and calls Blue 5 to compute
the physics. It projects the result into LSML and publishes the selected
picture's state through a fresh LSDP transaction to a dedicated native
receiver. Solar and Vision compose the 3D source and the LSML graphics.
The connector correlates the producer and browser receipts and, when
render validation is requested, returns the digest of the composite
frame. The [Orion connector contract](https://github.com/ZabLaboratory/Orion/blob/main/docs/development/continuum-replay.md)
describes the exact ownership and verification.

The demo's replay target has its own process and state. A simulation tick,
a native LSDP receipt, a composite frame digest and a decoded Program frame
are separate observations. Use receiver and timing checks for on-air
results, physical display or 1080p60 qualification.

## Select the platform and package

- Windows uses D3D11. The full bundle adds [CEF](../plugins/pulsar-browser/README.md)
  and its helper. DirectShow consumers read CPU NV12 frames. The optional
  D3D11 helper stays inside the return transport.
- The [Linux build](linux-port/INSTALL.md) uses OpenGL/EGL and
  [POSIX return queues](../plugins/pulsar-linux-compat/README.md). Check
  Linux module registration, devices and dependencies on the target machine.
- Both Windows bundles include the [Trinity tools](trinity/README.md)
  and the Continuum module. A standalone Trinity build can exercise the
  tool protocols without libobs. See [distribution](DISTRIBUTION.md) for
  the assets and [status](STATUS.md) for the qualification scope.

Keep the worker, libobs, modules, data and helpers from one build together.
See [development](DEVELOPMENT.md) for the two patch series and
[distribution](DISTRIBUTION.md) for package boundaries.

## Shut down cleanly

Stop outputs and wait for finalization while control is available. Request
graceful exit and wait for the worker. The bootstrap drains WebSocket work
and, when loaded, browser callbacks before releasing frontend state and
libobs. Treat a failed barrier or forced termination as an incomplete
shutdown. Verify any recording and journal before relying on them.
