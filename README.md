# Pulsar

[![Release](https://img.shields.io/github/v/release/ZabLaboratory/Pulsar?logo=github)](https://github.com/ZabLaboratory/Pulsar/releases/latest)
[![Windows x64](https://img.shields.io/badge/runtime-Windows%20x64-0078d4)](#install)
[![Client MIT](https://img.shields.io/badge/client-MIT-2ea44f)](packages/pulsar-client/LICENSE)
[![Runtime GPL](https://img.shields.io/badge/runtime-GPL--2.0--or--later-blue)](LICENSE)

Pulsar is a headless live production engine built on OBS. A host application
controls capture, GPU composition, encoding, recording, replay and RTMP/RTMPS
destinations over authenticated obs-websocket v5. The host owns the interface,
scene authoring and automation. Pulsar runs in its own process.

| Target | Where to start | Qualification boundary |
|---|---|---|
| Windows x64 | [Install the 5.0.0 release](#install) or [build from source](docs/DEVELOPMENT.md) | The full bundle includes CEF. Check actual device and encoder availability at startup. |
| Linux x86_64 | [Build and install the headless runtime](docs/linux-port/INSTALL.md) | The original Ubuntu proof used software rendering, x264 and local RTMP. The tarball has no release signature. |
| Host integration | [TypeScript client](packages/pulsar-client/README.md) and [embedding guide](docs/PRISM-EMBEDDING.md) | Verify the extracted executable and manifest for each installation. |
| Local development | [Trinity](docs/trinity/README.md) and [encoder validation](docs/encoder-bench/SYNTHESE-OBJECTIF-2.md) | The Windows archives include Trinity. Enable the Studio input explicitly and rehearse the planned workload before a show. |

## Pulsar 5.0

The [Studio rehearsal](trinity/studio/README.md) drives one or two native
production cells. Eight clocked inputs feed a mix/effects bank, two
straight-alpha keys, stereo audio, multiview and tally. Continuum can
check a reconstructed show against retained input. The opt-in Windows
Program input connects the mix to Pulsar encoders and Theseus. See the [Windows qualification and limits](docs/releases/5.0.0.md) before deployment.

## Switch a scene

1. Prepare the desired Preview on the inactive lane. Keep both A/B producers
   alive and check the admitted revision.
2. Submit `Take` for that preparation. The default Cut swaps the Program and
   Preview roles at a video-frame boundary. The stable views, encoder, outputs
   and common Program audio route remain attached.
3. Match `TakeCommitted` to the intent, revision, frame identity and `role_map`.
   If a reply is lost, reconcile with `GetState` before issuing another command.

In the integrated workflow, Prism passes the operator's intent to Orion.
Orion decides which scene can go live. Solar and Vision prepare its rendering.
Pulsar owns the media commit. Read the [authority rules](docs/architecture/switch-authority.md),
[wire contract](scripts/contracts/scene_switch_v1/README.md) and
[protocol](docs/PROTOCOL.md) before implementing a controller.

Fade and Stinger require `PULSAR_DUAL_LANE_TRANSITIONS=1`. Preview audio and
audio-follow-video remain outside the supported dual-lane contract. Use the
[capture guide](docs/architecture/capture-paths.md) before changing scene items.
Upstream support for a device, plugin or transport alone says nothing about
its availability in a Pulsar distribution.

## Install

Download `pulsar-windows-x64-full-v5.0.0.zip` and
`prism-pulsar-runtime-manifest.json` from the [Windows 5.0.0 release](https://github.com/ZabLaboratory/Pulsar/releases/tag/v5.0.0).
Use the light archive only for hosts that do not need browser sources.
Run this example from the directory containing the two downloaded files.

```powershell
$manifest = Get-Content -Raw -LiteralPath 'prism-pulsar-runtime-manifest.json' | ConvertFrom-Json
$archive = 'pulsar-windows-x64-full-v5.0.0.zip'
$hash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
if ($manifest.version -ne '5.0.0' -or $manifest.artifact_name -ne $archive -or "sha256:$hash" -ne $manifest.artifact_sha256) {
    throw 'Archive does not match the release manifest'
}
Expand-Archive -LiteralPath $archive -DestinationPath '.\pulsar-5.0.0'
& '.\pulsar-5.0.0\bin\64bit\pulsar.exe' --version | Out-String
```

Expect `5.0.0`. Keep the directory layout intact. Give each running child a
private runtime directory, authenticate over loopback and inspect capabilities.
A ready listener alone cannot establish that the scene renders or the stream
reaches its destination.

## Further reading

- [Documentation index](docs/README.md) and [system architecture](docs/ARCHITECTURE.md)
- [Operational runbooks](docs/runbooks/README.md) and [open checks](docs/WORK-ITEMS.md)
- [OBS patch inventory](docs/LIBOBS-CHANGES.md) and [release history](CHANGELOG.md)
- [Native runtime license](LICENSE), [client license](packages/pulsar-client/LICENSE) and [distribution policy](LICENSE-INVARIANTS.md)
