# @clodocapeo/pulsar-bundle

Launch the Light Windows x64 runtime from a Node 18+ ESM application. This
package exports `spawn`, `SpawnOptions`, `SpawnedPulsar` and the
[client API](../pulsar-client/README.md). If another process already owns
Pulsar, connect with the client alone.

## Install from release files

Download the client tarball, Light launcher tarball and
`pulsar-windows-x64-v5.0.0.zip` from [GitHub](https://github.com/ZabLaboratory/Pulsar/releases/tag/v5.0.0).
The public npm registry lacks version 5.0.0. Check the
[release digests](../../docs/DISTRIBUTION.md) before installation. Put the
tarballs under `vendor` in the host project and extract the verified ZIP
to a fresh directory. In a dedicated PowerShell session run

```powershell
$env:PULSAR_BUNDLE_SKIP_POSTINSTALL = '1'
npm install --save-exact ./vendor/clodocapeo-pulsar-client-5.0.0.tgz ./vendor/clodocapeo-pulsar-bundle-5.0.0.tgz
```

Pass the extraction root as `binariesPath`. It must contain
`bin/64bit/pulsar.exe`, `data` and `obs-plugins`. Light includes Windows
capture modules, WASAPI and output control. Use [Full](../pulsar-bundle-full/README.md)
for CEF, text, VLC and NVIDIA effect modules. Light includes browser loader
files without the CEF payload required to run them.

```js
import { spawn } from "@clodocapeo/pulsar-bundle"

const runtime = await spawn({
  binariesPath: "C:/Broadcast/Pulsar/5.0.0/light",
  env: { PULSAR_LEGACY_ALIAS: "dedicated" }
})
try {
  const { activeEncoder } = await runtime.client.capabilities.get()
  console.info(runtime.runtimeInstanceId, runtime.port, activeEncoder)
} finally {
  await runtime.shutdown()
}
```

## Understand the launch contract

| Option | Behavior |
| --- | --- |
| `binariesPath` | Defaults to the package's `binaries` directory. Pass an absolute path for staged installations. |
| `env` | String overrides for the child environment. Supply `PULSAR_PORT` here to pin a nonzero port. Otherwise the launcher picks a free loopback port. |
| `readyTimeoutMs` | Defaults to 30,000 ms for the idle marker. The launcher then reads private configuration and authenticates. |
| `onLog(stream, line)` | Receives masked, length-limited native lines. Direct access to `child` pipes bypasses masking. |
| `onPrismLog(event)` | Receives structured lifecycle, client and native log events. Limit which fields reach telemetry. |

`spawn()` resolves to a connected `client` plus `child`, `port`,
`libobsVersion`, `runtimeInstanceId`, `runtimeDir` and `shutdown()`.
Choose a unique `PULSAR_RUNTIME_INSTANCE_ID` or let the launcher generate
one. An explicit `PULSAR_RUNTIME_DIR` remains yours. Generated working
directories are temporary. Set `PULSAR_RECORD_DIR` and `PULSAR_LOG_DIR` to
persistent locations if needed. Finalize outputs before calling the
idempotent `shutdown()`. Verify exit separately after a forced stop.

## Diagnose an installation

The [postinstall script](scripts/postinstall.mjs), when permitted to run,
downloads the versioned ZIP into `binaries` unless skipped. A trusted mirror
can supply `PULSAR_BUNDLE_DOWNLOAD_URL`. The script prints the URL, so keep
credentials out of it. It trusts `.version-stamp`, replaces a stale cache
before downloading and can return success on a network or HTTP error. It
does not verify a digest. Prefer the verified manual path above.

| Symptom | Check |
| --- | --- |
| `EBADPLATFORM` | The package declares `win32` and `x64`. |
| `PULSAR_BINARY_UNAVAILABLE` | Verify the actual executable under the selected extraction root. |
| `PULSAR_RUNTIME_ID_INVALID` | Use `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`. |
| `PULSAR_PROCESS_EXITED` or `PULSAR_READY_TIMEOUT` | Inspect masked boot errors, module layout, leases and port conflicts. |
| `PULSAR_CONFIG_MISSING` or `PULSAR_CONFIG_INVALID` | Inspect the private runtime directory and permissions. Never log the password. |

See the [embedding guide](../../docs/PRISM-EMBEDDING.md) for shutdown,
recovery, Electron resources and DirectShow readers. The launcher is
[GPL-2.0-or-later](LICENSE).
