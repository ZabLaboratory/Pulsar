<p align="center">
  <img src="docs/assets/pulsar.svg" width="100%" alt="Pulsar 5.0. Two live video lanes feed Preview and Program. A Take puts the next camera on air while the audio mix continues.">
</p>

<p align="center">
  <a href="https://github.com/ZabLaboratory/Pulsar/releases/tag/v5.0.1"><img src="docs/assets/release.svg" alt="Release v5.0.1"></a>
  <a href="docs/DISTRIBUTION.md"><img src="docs/assets/windows.svg" alt="Windows x64"></a>
  <a href="docs/PROTOCOL.md"><img src="docs/assets/protocol.svg" alt="obs-websocket v5"></a>
  <a href="docs/trinity/README.md"><img src="docs/assets/trinity.svg" alt="Trinity included"></a>
  <a href="LICENSE"><img src="docs/assets/license.svg" alt="Runtime GPL-2.0-or-later"></a>
</p>

<p align="center">
  <a href="#get-pulsar"><strong>Downloads</strong></a> ·
  <a href="#check-the-runtime">Quick start</a> ·
  <a href="docs/README.md">Handbook</a> ·
  <a href="docs/STATUS.md">Status</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/contracts/README.md">API</a> ·
  <a href="docs/DEVELOPMENT.md">Build</a>
</p>

# Pulsar 5.0

Pulsar is a headless live production engine built on OBS. Run it beside your application to capture sources, mix scenes, encode video, record a show and send Program to multiple destinations. Your application owns the controls. Pulsar owns the media clock and runs in a separate process.

Imagine a director preparing a close-up while a wide shot is on air. Both sources stay live. The director checks Preview and presses **Take**. Pulsar switches the video roles at a frame boundary, keeps the Program audio mix connected and reports the frame where the change happened. The host can now update its on-air indicator.

## Get Pulsar

Choose one **Windows x64** archive from the [5.0.1 release](https://github.com/ZabLaboratory/Pulsar/releases/tag/v5.0.1). Both contain the runtime and Trinity tools.

| Download | Choose it for |
| --- | --- |
| [Full · 188 MB](https://github.com/ZabLaboratory/Pulsar/releases/download/v5.0.1/pulsar-windows-x64-full-v5.0.1.zip) | Browser overlays, native text, VLC inputs or NVIDIA effects. Use this archive with the [runtime manifest](https://github.com/ZabLaboratory/Pulsar/releases/download/v5.0.1/prism-pulsar-runtime-manifest.json). |
| [Light · 60 MB](https://github.com/ZabLaboratory/Pulsar/releases/download/v5.0.1/pulsar-windows-x64-v5.0.1.zip) | Capture, mixing, recording and streaming without the browser runtime. |
| [Client and launchers](docs/DISTRIBUTION.md#host-packages) | Embed either edition in a Node or Electron host. Install the matching tarballs from GitHub. |

## Check the runtime

Download **Full**. Open PowerShell in your download directory. This example verifies the archive, extracts it into a new directory and prints the version. It starts no stream.

```powershell
$ErrorActionPreference = 'Stop'
$zip = 'pulsar-windows-x64-full-v5.0.1.zip'
$sha256 = 'e43af3917693c099b9be6a7358a6b88ec72bf95d702d8e52c2aa19bf234153dc'
if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $sha256) {
    throw 'Unexpected Pulsar archive'
}
$destination = './pulsar-5.0.1'
if (Test-Path -LiteralPath $destination) { throw 'Choose a new directory' }
Expand-Archive -LiteralPath $zip -DestinationPath $destination
& "$destination/bin/64bit/pulsar.exe" --version | Out-String
```

Expect `5.0.1`. Leave the runtime tree intact. For Light or an automated install, see [all six checksums](docs/SHA256SUMS) and [distribution](docs/DISTRIBUTION.md).

## Run a first show

- **From a host**, [launch a private child](docs/PRISM-EMBEDDING.md), authenticate on loopback and inspect capabilities. Follow [one switch](docs/architecture/switch-authority.md) and check the recorded picture and sound.
- **From the command line**, run the [two-input Studio exercise](trinity/studio/README.md#rehearse-a-show). It produces a mix, a handoff and two journals you can verify locally.
- **Before going live**, review [release status](docs/STATUS.md) and [the operating checklist](docs/OPERATIONS.md). The target is 1920 × 1080 at 60 fps. Budget the actual sources, effects, encoders and receiving path.

## Inside Trinity

| Component | Role in a show |
| --- | --- |
| [Concordia](trinity/concordia/README.md) | Share a timestamped feed between independent readers and detect missing samples. |
| [Continuum](trinity/continuum/README.md) | Record changes, verify journals and [replay an editable input track](docs/trinity/continuum-replay.md) with a host controller. |
| [Theseus](trinity/theseus/README.md) | Publish encoded media and manage handoffs across compatible inputs. |

[Studio and Twin](docs/trinity/README.md) connect the mix, supervised cells
and renderer. Any host can launch the Trinity tools using their local
interfaces. In [Vector Cup](https://github.com/ZabLaboratory/Orion/tree/main/cmd/vector-cup),
Orion connects Continuum replay to Blue 5 physics, a private native LSDP
receiver and Solar/Vision rendering. Change a driving input and replay
the new race outcome. See [the architecture](docs/ARCHITECTURE.md#trinity-media-paths)
for the media paths and connector responsibilities.

## Develop and distribute

Start with the [build guide](docs/DEVELOPMENT.md), [plugin map](plugins/README.md) and [OBS patch inventory](docs/LIBOBS-CHANGES.md). The native runtime uses [GPL-2.0-or-later](LICENSE). The [TypeScript client](packages/pulsar-client/LICENSE) has its own MIT license. Keep the [host boundary](LICENSE-INVARIANTS.md) intact.
