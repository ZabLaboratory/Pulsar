# Native component directory

Start with the symptom or operation below. The [top-level build](../CMakeLists.txt)
assembles one worker, a static frontend, loadable modules and shared headers.
Keep all native targets on the same patched OBS ABI. Use the
[host protocol](../docs/PROTOCOL.md) across the process boundary.

| Operation | Owner | Where to look |
|---|---|---|
| Start or stop a worker | [Headless](pulsar-headless/README.md) | Executable, runtime leases, startup checks, logs and teardown |
| Prepare Preview and take Program | [Frontend](pulsar-frontend-stub/README.md) | Static library, `pulsar-scene-switch` and `pulsar-transitions`, common audio and singleton outputs |
| Authenticate, dispatch and subscribe | [WebSocket](pulsar-websocket/README.md) | `obs-websocket` module, v5 requests, events and output verification |
| Inspect capabilities or control destinations | [Multi-stream](pulsar-multi-stream/README.md) | `pulsar` vendor, shared bitrate, monitoring and diagnostics |
| Load a page | [Browser](pulsar-browser/README.md) | `browser_source`, `obs-browser` events, CEF helper, callback lifetime and optional Vision queue |
| Replace one managed page across scenes | [Scene source](pulsar-scene-source/README.md) | `pulsar-scene` vendor and the managed item sweep |
| Change a capture's appearance in one scene | [Capture effects](pulsar-capture-effects/README.md) | `pulsar-capture-effects` vendor, framing, paint, blends and group composition |
| Vignette a shared source | [Camera effects](pulsar-camera-effects/README.md) | `pulsar_vignette_filter` |
| Check installed NVIDIA SDKs | [NVIDIA loading](pulsar-nv-secure-load/README.md) | Header-only policy for the Windows module and capability probe |
| Interpret an output failure | [Output classification](pulsar-output-classify/README.md) | Header shared by frontend and registry |
| Read Linux returns or use CPU filters | [Linux compatibility](pulsar-linux-compat/README.md) | POSIX queues, V4L2 and filter registrations |
| Journal worker events or ingest Windows Studio media | [Continuum](pulsar-continuum/README.md) | Optional engine module in the Trinity build |

## Trace a change

1. Find the request in the WebSocket handler table or the vendor owner's
   registration. Keep each vendor name under one owner.
2. Follow the mutation into a live scene, encoder or output. For view swaps,
   queue lifetimes and graphics internals, consult the
   [OBS patch inventory](../docs/LIBOBS-CHANGES.md).
3. Select a probe from the component guide. Check the packaged worker's
   registration and the resulting pixels, audio or state separately.
   Preserve the [distribution layout](../docs/DISTRIBUTION.md) when staging.

See the [runtime diagram](../docs/ARCHITECTURE.md) for the full process and
the [capture decision guide](../docs/architecture/capture-paths.md) for
source versus scene ownership.
