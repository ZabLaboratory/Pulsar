# Pulsar contributor context

Read the [overview](README.md), [architecture](docs/ARCHITECTURE.md),
[protocol](docs/PROTOCOL.md), [embedding guide](docs/PRISM-EMBEDDING.md) and
[OBS inventory](docs/LIBOBS-CHANGES.md) before editing the runtime.

- The authenticated WebSocket is the host API. Keep libobs, CEF and native
  modules out of the host address space and out of `app.asar`. Preserve
  directory layout and keep binaries from different revisions separate.
- Change [scene-switch v1](scripts/contracts/scene_switch_v1/README.md) only
  through a versioned decision. Orion admits a scene intent. Pulsar owns
  `TakeCommitted`. Cut is the default. Fade and Stinger require
  `PULSAR_DUAL_LANE_TRANSITIONS=1`. The common Program audio route excludes
  Preview audio and audio-follow-video.
- Keep `SetCaptureSource` for legacy replacement only. Consult the
  [capture guide](docs/architecture/capture-paths.md) before adding paths.
- Route logs through `onLog` or `onPrismLog`. Raw child output bypasses
  redaction. Check capabilities and actual output after readiness.
- Record every OBS patch in the inventory. Check the target platform,
  submodule revision, extracted runtime and workload before claiming
  compatibility or performance. Consult the [build guide](docs/DEVELOPMENT.md)
  and [open checks](docs/WORK-ITEMS.md).
