# Pulsar

[![Release](https://img.shields.io/github/v/release/ZabLaboratory/Pulsar?logo=github)](https://github.com/ZabLaboratory/Pulsar/releases/latest)
[![Pipeline](https://github.com/ZabLaboratory/Pulsar/actions/workflows/pipeline.yml/badge.svg)](https://github.com/ZabLaboratory/Pulsar/actions/workflows/pipeline.yml)
[![Windows x64](https://img.shields.io/badge/runtime-Windows%20x64-0078d4)](#install)
[![Client MIT](https://img.shields.io/badge/client-MIT-2ea44f)](packages/pulsar-client/LICENSE)
[![Runtime GPL](https://img.shields.io/badge/runtime-GPL--2.0--or--later-blue)](LICENSE)

**A programmable live production engine, built on OBS.**

> **Status — last verified 2026-12-08.**
> **Version: 3.0.2** (the previous README still said 3.0.0 — corrected here).
> **State: active.** Last commit 2026-11-21 (#305, "Retain the verified native scene composition across capture edits").
> **Open issues: 0** (verified 2026-12-08).
> Pulsar is the most solid, production-ready piece of the ZabLaboratory / Lumencast ecosystem as of this date. It is maintained by a single maintainer (ClodoCapeo).

## What it is

Pulsar is a fork of OBS reduced to a **headless Windows x64** service, controlled
over WebSocket (obs-websocket v5 + vendors). It brings capture, composition,
encoding, recording and streaming into a process your application controls.
Embed it with the TypeScript SDK, run it as a local media service, or connect
your own obs-websocket v5 client.

Pulsar 3.x adds a validated **Preview/Program production core**: prepare the next
scene on a hot lane, commit a Cut at a video-frame boundary, and keep the encoder,
outputs and Program audio attached throughout.

[Download 3.0.2](https://github.com/ZabLaboratory/Pulsar/releases/tag/v3.0.2) ·
[Release notes](docs/releases/3.0.0.md) ·
[Protocol](docs/PROTOCOL.md) ·
[Client API](packages/pulsar-client/README.md) ·
[Build from source](#build-from-source) ·
[All libobs changes](docs/LIBOBS-CHANGES.md) ·
[Documentation index](docs/README.md)

## What it is NOT

- **Not OBS Studio.** There is no OBS Studio window, no OBS UI, and no general-purpose
  OBS plugin host. It is a headless engine driven by a host application.
- **Not cross-platform.** The native runtime is **Windows x64 only**. The JavaScript
  packages are ESM and require **Node.js 18 or later**, but they only drive a Windows runtime.
- **Not a scene authoring tool.** Your application owns scene authoring, the operator
  interface and automation. Pulsar owns the local media execution.
- **Not a promise of NDI, AJA, DeckLink, VST hosting, or arbitrary third-party OBS
  plugins.** Those are not promised by the standard distributions. Do not equate
  upstream OBS support with a module shipped and tested by Pulsar.

## Place in the ecosystem

Pulsar is the **render / broadcast engine** of the ZabLaboratory platform, inside the
wider Lumencast + ZabLaboratory OBS refonte:

```
ZabCanvas (scene authoring, LSML bundles)
  → Orion (Go, show execution) → Solar (versioned scene render runtime)
  → Pulsar (OBS headless, Windows) : GPU composition / CEF / encoding / RTMP
  → Prism (Electron control station) : embeds Pulsar via pulsar-bundle-full
```

Related repositories (org `ZabLaboratory`, unless noted):

- [Prism](https://github.com/ZabLaboratory/Prism) — Electron control station that embeds Pulsar.
- [Orion](https://github.com/ZabLaboratory/Orion) — Go runtime that executes shows.
- [Solar](https://github.com/ZabLaboratory/Solar) — versioned scene render runtime, used for Pulsar CEF browser sources.
- [Lumencast](https://github.com/Lumencast/lumencast-protocol) (org `Lumencast`) — the open LSDP/1 + LSML protocol standard.

Note: Prism currently depends on `pulsar-bundle-full@3.0.1` while Pulsar is at 3.0.2.
Check the Prism repository before assuming the embedded version matches.

## The production model

```text
Capture / browser / media sources
               |
        +------+------+
        |  Hot lanes  |
        |    A   B    |
        +------+------+
               | Prepare -> Take -> frame-boundary commit
        +------+--------+
        | Stable views  |
        | Program   PVW |
        +------+--------+
               |
     Encoders · DirectShow returns
               |
       Stream · Record · Replay
```

The lanes exchange On-Air and Preview roles; their producers stay alive.
Downstream consumers keep their stable view bindings. Program audio follows an
explicit common route across Cuts.

The `pulsar.scene-switch.v1` contract defines `Prepare`, `Take`, `Abort`,
revisions, ordering and idempotency. Consumers observe `TakeCommitted` and its
frame identity to know when a switch happened.

Cut is the default. Set `PULSAR_DUAL_LANE_TRANSITIONS=1` to enable the optional
Fade/Stinger composition path. Preview audio and audio-follow-video are outside
the supported dual-lane audio contract.

Read the [scene-switch contract](scripts/contracts/scene_switch_v1/README.md)
and [runtime protocol](docs/PROTOCOL.md#scene-switch-runtime-vendor-v1)
before integrating a production control surface.

## Install

The native runtime supports **Windows x64**. The JavaScript packages are ESM and
require **Node.js 18 or later**.

| Package | Choose it when |
|---|---|
| [`@clodocapeo/pulsar-bundle-full`](packages/pulsar-bundle-full/README.md) | You need the runtime with browser/CEF, native text and VLC modules. |
| [`@clodocapeo/pulsar-bundle`](packages/pulsar-bundle/README.md) | You need the smaller runtime without those full-bundle modules. |
| [`@clodocapeo/pulsar-client`](packages/pulsar-client/README.md) | Your application connects to a runtime whose lifecycle is managed elsewhere. |

```powershell
npm install @clodocapeo/pulsar-bundle-full@3.0.2
```

Both bundle packages expose the same `spawn()` API and include the matching client.
Their installation step downloads the Windows archive for the package version.
For offline distribution, custom binary locations and download troubleshooting,
see the [bundle guide](packages/pulsar-bundle-full/README.md).

You can also download the light or full ZIP directly from the
[GitHub release](https://github.com/ZabLaboratory/Pulsar/releases/tag/v3.0.2).

### First run

Save this as `hello-pulsar.mjs`:

```js
import { spawn } from "@clodocapeo/pulsar-bundle-full";

const pulsar = await spawn({
  readyTimeoutMs: 60_000,
  env: {
    PULSAR_RESOLUTION: "1920x1080",
    PULSAR_FPS: "60",
    PULSAR_VIDEO_ENCODER: "x264",
  },
});

try {
  const video = await pulsar.client.video.get();
  console.log({
    runtimeInstanceId: pulsar.runtimeInstanceId,
    runtimeDir: pulsar.runtimeDir,
    port: pulsar.port,
    libobsVersion: pulsar.libobsVersion,
    video,
  });
} finally {
  await pulsar.shutdown();
}
```

```powershell
node hello-pulsar.mjs
```

`spawn()` starts the native engine, waits for readiness and connects an
authenticated client. This example reads its configuration and shuts it down
cleanly. An unset capture source initially produces black video.

### Runtime ownership

Every spawned process gets a private runtime directory and a validated identity.
Configuration, logs and default recordings live in that directory, while the
executable and plugins are resolved from the installed bundle.

Automatically created runtime directories are temporary and cleaned up by
`shutdown()`. Set `PULSAR_RUNTIME_DIR` to an application-owned absolute directory,
or set `PULSAR_RECORD_DIR` to a durable recording destination, when files must
survive the session.

Native hosts can parse the single `PULSAR_READY` stdout line to obtain the
loopback URL and session password. Keep those credentials private. The Node
bundle handles this handshake and redacts the password from its public log
callbacks.

See the [embedding contract](docs/PRISM-EMBEDDING.md) for lifecycle, readiness and
artifact verification.

## Control surfaces

| Surface | Purpose |
|---|---|
| `client.obs` | Baseline obs-websocket v5 calls and events. |
| `client.destinations` | Create, start, stop and remove Twitch, YouTube, custom RTMP/RTMPS and local-file destinations. |
| `client.video` / `client.adaptive` | Read encoder settings, adjust bitrate and configure adaptive bitrate. |
| `client.record` / `client.stream` | Compatibility recording/streaming lifecycle; recording is separate from `vod_local` destinations. |
| `client.audio` | Input mute/device/monitoring controls and common Program-audio route readback. |
| `client.capabilities` | Runtime manifest: presence, supported settings and mutation regimes. |
| `pulsar-scene` vendor | Manage a browser capture source through `SetCaptureSource` / `GetCaptureSource`. |
| `pulsar-scene-switch` vendor | Dual-lane preparation, commit, abort and state inspection. |

The scene-switch commands use `CallVendorRequest`; they are not top-level
obs-websocket requests. For example, with a running `pulsar` instance:

```js
const response = await pulsar.client.obs.call("CallVendorRequest", {
  vendorName: "pulsar-scene-switch",
  requestType: "GetState",
  requestData: {},
});
console.log(response.responseData);
```

For browser capture, the **full bundle** supplies CEF. Your application serves
the scene and provides its URL through the
[`pulsar-scene` API](plugins/pulsar-scene-source/README.md).
Use the scene-switch contract for coordinated Preview/Program changes.

Use `kind: "twitch"` for Twitch: the runtime selects its TLS ingest.
`rtmp_custom` accepts an RTMP/RTMPS URL and key; `vod_local` takes a fully resolved
file path. See [destinations](plugins/pulsar-multi-stream/README.md) and the
[typed client examples](packages/pulsar-client/README.md).

## Capture, composition and browser rendering

The native [camera-effects module](plugins/pulsar-camera-effects/README.md) adds
`pulsar_vignette_filter`. It darkens source edges on the GPU while preserving
alpha, with independent enable/bypass and bounded intensity, radius and softness.
Hosts expose it only when the runtime filter inventory registers it. It does
not require NVIDIA AI SDKs or create another capture producer.

Pulsar retains OBS's source and scene model. The engine loads the source types
provided by the selected bundle and the host's available hardware; query
`GetInputKindList` and the capability manifest instead of assuming that a DLL
in the archive means a source is operational.

| Input family | How it fits |
|---|---|
| Window / display / game capture | OBS Windows capture modules; the boot window descriptor is optional. Game capture is also in the light bundle. |
| DirectShow devices | Cameras and compatible video devices when the ATL-dependent module is built and the device exists. |
| Images and media | Image sources and FFmpeg media playback; VLC-backed sources belong to the full distribution and still require an available VLC runtime. |
| Browser sources | Full bundle only: Pulsar's CEF fork renders HTML/CSS/JS without an OBS Studio window. |
| Native text | GDI+/FreeType text modules in the full distribution, subject to actual source registration and installed fonts. |
| Audio inputs | Desktop loopback, opt-in microphone and opt-in process loopback; independent of the dual-lane video role map. |

### Two scene-control paths

The baseline v5 scene/input/item APIs serve general OBS-compatible authoring.
The older `pulsar-scene:SetCaptureSource` helper replaces Pulsar-managed
capture items with one browser source and removes prior managed items across
scenes. It is useful for a single composed page, but it is not a substitute
for preparing an independent Preview lane.

For production switching, use `pulsar-scene-switch`: inspect `GetState`,
prepare the current Preview lane, wait for `PreviewReady`, issue Take with
matching revisions, and observe `TakeCommitted`.

## Streaming, recording and replay

See [destinations](plugins/pulsar-multi-stream/README.md), the
[protocol](docs/PROTOCOL.md) and the [documentation index](docs/README.md).
Recording (`vod_local`) is a separate destination from the compatibility
`client.record` lifecycle — do not confuse the two.

## Observability and measurement

Pulsar documents its embedding contract strictly: SHA-256 manifest verification,
no libobs FFI from the host, private runtime directories, redacted secrets.
See [docs/PRISM-EMBEDDING.md](docs/PRISM-EMBEDDING.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## How Pulsar modifies OBS and libobs

Pulsar patches libobs — **52 documented patches** in
[docs/LIBOBS-CHANGES.md](docs/LIBOBS-CHANGES.md). Any fork maintenance, rebase
onto a newer OBS, or security fix in libobs must go through that patch set.
This is a real maintenance cost: Pulsar is a fork, not a plugin.

## Known limits and open points (verified 2026-12-08)

- **Windows only** — no macOS / Linux runtime.
- **NDI not promised** (see above).
- **Fork maintenance** — 52 libobs patches to carry across OBS rebases.
- **No public performance proof** — no published benchmark; do not quote
  performance numbers that are not in `docs/` or `evidence/`.
- **Capture paths overlap** — legacy `pulsar-scene-source`, `pulsar-browser` (CEF)
  and `pulsar-capture-effects` coexist; use the scene-switch contract for
  production switching, not the legacy helper.
- **`.secrets.baseline` at the repository root** (about 2.2 MB, reported 2026-12-08):
  its presence and contents were flagged for verification and were **not**
  re-verified in this README pass. Check it before trusting it, and do not
  treat a baseline file as proof that no secret is present.
- **Version drift with Prism** — Prism embeds `pulsar-bundle-full@3.0.1`
  while Pulsar is at 3.0.2 (see Prism repository).

No open GitHub issues at the last check (2026-12-08).

## Build from source

See [docs/README.md](docs/README.md) and the build documentation in `docs/`.
Building requires a Windows x64 toolchain; the runtime is not built or tested
on other platforms.

## Troubleshooting

See [docs/README.md](docs/README.md) and the protocol documentation.
If a Take fails, check `GetState` revisions first: a Take with a stale revision
is rejected by design.

## License

- **Runtime (native engine): GPL-2.0-or-later** — see [LICENSE](LICENSE).
- **TypeScript client (`packages/pulsar-client`): MIT** — see
  [packages/pulsar-client/LICENSE](packages/pulsar-client/LICENSE).

The dual licence is deliberate: embedding the runtime means accepting the GPL
terms for the runtime; the client SDK alone is MIT.
