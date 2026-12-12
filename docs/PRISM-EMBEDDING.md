# Embed Pulsar in Prism

Pulsar runs as a separate Windows x64 process. The host owns the binary
selection, child lifetime, recordings and recovery policy. Keep libobs, CEF
and plugins outside the Electron address space. Use the authenticated
[WebSocket API](PROTOCOL.md) from the main process. Expose only the actions
the renderer needs.

## Stage a matching release

Use the [GitHub v5.0.0 assets](https://github.com/ZabLaboratory/Pulsar/releases/tag/v5.0.0).
The release supplies local npm tarballs. Version 5.0.0 is unavailable from
the public npm registry. The [distribution guide](DISTRIBUTION.md) covers
the six assets and their checksums.

1. For Prism, download `prism-pulsar-runtime-manifest.json`, the Full ZIP,
   the client and the Full launcher tarballs. Check all four SHA-256 values
   against the release inventory before installing. The manifest identifies
   the **Full** archive. Light omits the browser runtime.
2. Keep the two tarballs in the host project's `vendor` directory. Install
   both in one operation so the launcher's exact client dependency resolves
   locally. Keep the tarballs available to future lockfile installs. Other
   dependencies still need a configured registry or an npm cache.
3. Extract the ZIP to a fresh directory. Ship its entire tree under an
   unpacked resource directory such as `resources/pulsar/5.0.0`. Keep
   `bin/64bit`, `obs-plugins/64bit`, `data` and the browser helper and
   resource files together. Never overlay a running installation.

Run this example in a dedicated PowerShell session from the host project.
The environment switch skips the launcher's download. Keep it set for
subsequent installs that also use a staged archive.

```powershell
$env:PULSAR_BUNDLE_SKIP_POSTINSTALL = '1'
npm install --save-exact ./vendor/clodocapeo-pulsar-client-5.0.0.tgz ./vendor/clodocapeo-pulsar-bundle-full-5.0.0.tgz
if ($LASTEXITCODE -ne 0) { throw 'Launcher installation failed' }
$archive = './vendor/pulsar-windows-x64-full-v5.0.0.zip'
$expected = '53e85641ac1cafc6915f4d5113a71fe4267524f1caabae745dba35a7e09a785b'
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expected) {
    throw 'Unexpected Full archive'
}
$stage = './resources/pulsar/5.0.0'
if (Test-Path -LiteralPath $stage) { throw 'Choose an empty release location' }
Expand-Archive -LiteralPath $archive -DestinationPath $stage
if (!(Test-Path -LiteralPath "$stage/bin/64bit/pulsar.exe" -PathType Leaf)) {
    throw 'Incorrect runtime layout'
}
```

Configure your packager to copy the staged directory into the installed
resources **outside** `app.asar`. Check the installed files as well as the
build directory. Keep a single Pulsar browser loader. Mixing another
obs-browser DLL or moving CEF resources can leave a source registered with
no usable frames.

## Launch from Electron

Use Node 18 or newer and ESM. This read-only startup check runs in the
packaged main process. It leaves no production output active. A long-lived
host should retain the returned handle until its own stop sequence.

```js
import { join } from "node:path"
import { spawn } from "@clodocapeo/pulsar-bundle-full"

const runtime = await spawn({
  binariesPath: join(process.resourcesPath, "pulsar", "5.0.0"),
  readyTimeoutMs: 60_000,
  env: { PULSAR_LEGACY_ALIAS: "dedicated" },
  onPrismLog: ({ severity, code }) => console.info(severity, code)
})
try {
  const caps = await runtime.client.capabilities.get()
  const { inputKinds } = await runtime.client.obs.call("GetInputKindList")
  if (!inputKinds.includes("browser_source")) throw new Error("CEF unavailable")
  console.info(runtime.runtimeInstanceId, runtime.libobsVersion, caps.activeEncoder)
} finally {
  await runtime.shutdown()
}
```

The [launcher](../packages/pulsar-bundle-full/src/spawn.ts) waits for the
`ready, idling` marker, reads `obs-websocket/config.json` inside this child's
runtime directory and authenticates against `127.0.0.1`. Its default marker
timeout is 30 seconds. A free port can be taken between allocation and bind.
Check that authentication and the requested capabilities both succeed.

| Setting | Ownership and consequences |
| --- | --- |
| `binariesPath` | Absolute root containing `bin/64bit/pulsar.exe`. Independent of the child working directory. |
| `PULSAR_RUNTIME_INSTANCE_ID` | Per-spawn namespace matching `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`. Omit for a generated identity. The log correlation ID is `PULSAR_SESSION_ID`. |
| `PULSAR_RUNTIME_ROOT` | Root for generated working directories. The launcher defaults to the system temporary directory. |
| `PULSAR_RUNTIME_DIR` | A nonempty per-spawn value makes the directory application-owned. Use a private path per child. The launcher attempts to remove generated directories after shutdown and startup failures. |
| `PULSAR_RECORD_DIR` and `PULSAR_LOG_DIR` | Set durable absolute paths outside the temporary directory when keeping recordings or logs. Protect the runtime directory and its credentials. |
| `PULSAR_PORT` | Set a nonzero port explicitly in `spawn({ env })` to pin it. An inherited fixed port alone does not pin the launcher. |

Use `onLog` or `onPrismLog`. Raw child output includes credentials.
The launcher masks common secret fields and truncates native lines. Treat
all diagnostic material as private even after masking.

## Launch without Node

Start the absolute executable with a private runtime directory and piped
stdout and stderr. Configure it through the environment. Drain both pipes
during startup and operation. Parse stdout by complete lines. The following
values are placeholders.

```text
PULSAR_SESSION <session-id>
PULSAR_READY ws=ws://127.0.0.1:<port> password=<password>
pulsar-headless: libobs <version> ready, idling (Ctrl+C to exit)
```

Match `^PULSAR_READY `, keep the password private and complete the
[handshake](PROTOCOL.md#connect-and-discover). Allow intervening log lines.
Reject early exit or timeout and reap only your child. The Windows executable
uses the GUI subsystem. The native harness can pass an inherited anonymous
shutdown event for redirected stdio. The Node launcher does not expose it.

## Keep state across a disconnect

1. Check child identity and liveness. A disconnected WebSocket can leave
   the recording, stream and destinations active.
2. Reconnect to the same runtime when possible. Reinstall subscriptions
   and read output state, destination IDs, role map, pending commands and
   revisions before issuing writes.
3. For an Orion scene intent, follow [switch authority](architecture/switch-authority.md).
   Wait for `PreviewReady` and the matching `TakeCommitted`. For a change
   within one lane, use the separate `pulsar-transitions` result.
4. After process replacement rediscover capabilities, reconstruct the
   desired configuration from host state and reconcile what actually exists.
   Treat old reservations and command IDs as belonging to the old runtime.

## Connect a video return

ProgramReturn and PreviewReturn carry video-only CPU NV12 samples.
The compatibility camera names have one lease. Default selection is
opportunistic. Set `PULSAR_LEGACY_ALIAS=required` when those names are
essential or `dedicated` / `off` to avoid claiming them. For a non-holder,
give the DirectShow reader the producer's `PULSAR_RUNTIME_INSTANCE_ID`
and `PULSAR_DIRECTSHOW_LEGACY_ALIAS=0`. Leaving both reader variables
absent selects compatibility names. Invalid identity or alias configuration
can prevent mapping access. The D3D11 transport is private to the helper.
See [operations](OPERATIONS.md) for runtime checks.

## Finalize before stopping

1. Save any replay while its encoders are still active and verify the saved
   path. Disarm replay.
2. Stop the recorder, singleton stream and each active registry destination.
   Wait for terminal states and final paths. Handle a pending recording
   flush as described in the [protocol](PROTOCOL.md#record-and-replay).
3. Copy any files needed from the temporary directory before shutdown.
4. Call `shutdown()` once and await it. Repeated calls share shutdown work.
   The launcher disconnects, requests child termination, waits up to five
   seconds and can escalate to `SIGKILL`. Check exit and owned helpers before
   deleting application state. Never kill helpers by image name.

Before accepting a deployment, repeat the test against the packaged app.
Check decoded browser frames, an actual switch, common Program audio,
saved recordings, destination state and clean exit. Track any skipped
hardware or remote receiver checks separately. A startup check establishes
only the local host connection and the capabilities it reads.
