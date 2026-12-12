# How Pulsar produces Program

Pulsar runs libobs in its own process. The host manages operator intent,
credentials and persistent state. Pulsar owns rendering, media time and the
observations that tell the host what actually happened. Start with the
[host lifecycle](PRISM-EMBEDDING.md) to launch a worker or the
[protocol](PROTOCOL.md) to inspect a running one.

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
                     streams, files and replay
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

## Select the platform and package

- Windows uses D3D11. The full bundle adds [CEF](../plugins/pulsar-browser/README.md)
  and its helper. DirectShow consumers read CPU NV12 frames. The optional
  D3D11 helper stays inside the return transport.
- The [Linux build](linux-port/INSTALL.md) uses OpenGL/EGL and
  [POSIX return queues](../plugins/pulsar-linux-compat/README.md). Check
  Linux module registration, devices and dependencies on the target machine.
- [Trinity](trinity/README.md) adds an optional in-process Continuum module
  and separate tools. The Windows Studio input can supply timed media.
  Journal persistence and downstream playback require separate checks.

Keep the worker, libobs, modules, data and helpers from one build together.
See [development](DEVELOPMENT.md) for the two patch series and
[distribution](DISTRIBUTION.md) for package boundaries.

## Shut down cleanly

Stop outputs and wait for finalization while control is available. Request
graceful exit and wait for the worker. The bootstrap drains WebSocket work
and, when loaded, browser callbacks before releasing frontend state and
libobs. Treat a failed barrier or forced termination as an incomplete
shutdown. Verify any recording and journal before relying on them.
