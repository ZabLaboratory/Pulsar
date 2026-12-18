# @clodocapeo/pulsar-client

Control a running Pulsar engine over obs-websocket v5 from Node 18+ with
ESM. This [MIT-licensed](LICENSE) package opens a connection. To start
and own a process, use the [Light](../pulsar-bundle/README.md) or
[Full](../pulsar-bundle-full/README.md) launcher. Both expose a connected
`runtime.client`.

## Mount an animated LSML surface

`mountAnimationLayer` attaches a host's Solar animation page to existing scenes.
It is exported from this package and from `@clodocapeo/pulsar-client/animation-layer`.
The host runs the LSML player and its clock. Pulsar's browser input renders it.
Use `standby: true` to preload silently, then `layer.route({sceneNames, volume,
muted})` to reuse the same input. An empty route parks it. `verify`, `route` and
`dispose` are serialized. The host retires the retained input with its runtime.
See the [animation layer contract](../../docs/contracts/animation-layer.md) for
ownership, readiness, audio, failure and cleanup constraints.

## Connect to an existing runtime

Download `clodocapeo-pulsar-client-5.0.1.tgz` from
[GitHub v5.0.1](https://github.com/ZabLaboratory/Pulsar/releases/tag/v5.0.1),
verify its [checksum](https://github.com/ZabLaboratory/Pulsar/blob/main/docs/DISTRIBUTION.md) and place it in the
host's `vendor` directory.

```powershell
npm install --save-exact ./vendor/clodocapeo-pulsar-client-5.0.1.tgz
```

Supply the actual authenticated endpoint and password through private
host configuration. The example uses two host-defined environment variables.
The client's URL fallback is `ws://127.0.0.1:4455`. A launched engine can
choose a different port.

```js
import { PulsarClient } from "@clodocapeo/pulsar-client"

const url = process.env.PULSAR_WS_URL
const password = process.env.PULSAR_PASSWORD
if (!url || !password) throw new Error("Missing session credentials")
const client = new PulsarClient()
client.on("connectionClosed", ({ code }) => console.info("Closed", code))
await client.connect({ url, password })
try {
  const { activeEncoder, regimes } = await client.capabilities.get()
  const route = await client.audio.programRoute()
  console.info(activeEncoder, regimes, route.routeId, route.observed)
} finally {
  await client.disconnect()
}
```

`connect` requests RPC version 1 and defaults `eventSubscriptions` to
`0x7ff`. Install listeners before issuing commands. If you narrow the
subscription mask, retain the output and vendor events needed by the
operations below.

## Choose a method

| Namespace | Methods and behavior |
| --- | --- |
| [capabilities](src/capabilities.ts) | `get()` returns the runtime manifest projection. Use `regimes` to distinguish live writes, boot choices and observations. A missing key grants no capability. |
| [video](src/video.ts) | `get()`, `set(patch)`, `setBitrate(kbps)`. Video bitrate can change live. Audio bitrate requires idle audio encoders. Select resolution, FPS, encoder, preset and profile at boot. |
| [adaptive](src/adaptive.ts) | `getState()`, `setEnabled(boolean)`, `enable()` and `disable()`. Disabling preserves the current bitrate. |
| [audio](src/audio.ts) | `specialInputs()`, `listInputs()`, `isMuted(name)`, `setMuted(name, muted)`, `toggleMuted(name)`, `listDevices(name)` and `setDevice(name, id)` control inputs. `listMonitoringDevices()` and `setMonitoringDevice(id)` control monitoring. `programRoute()` reads Program audio observations. |
| [destinations](src/destinations.ts) | `create(input)` reads back the new entry. Use `list()`, `start(id)`, `stop(id)`, `remove(id)`, `startAll()` and `stopAll()`. Compare `enabled` with `active` after a write. |
| [stream](src/stream.ts) | `start()`, `stop()` and `isActive()` target the singleton stream. Configure `rtmp_custom` via `SetStreamServiceSettings` first. |
| [record](src/record.ts) | `start()`, `pause()`, `resume()`, `isActive()` and `stop(timeoutMs)` target the singleton recorder. Wait for `outputTotalFrames > 0` before pausing. |
| [transitions](src/transitions.ts) | `getState()`, `configure(runtimeId, configOrNull)`, `switchLane(request)`, `getResult(runtimeId, commandId)` and `abort(runtimeId, commandId)` use `pulsar-transitions`. |

A destination input accepts `name` and `kind`. Supply `url` and `key` for
`rtmp_custom`, only a key for `twitch` or `youtube`, and a local MP4 path
as `url` for `vod_local`. The singleton recorder writes its own path.
`record.stop()` waits for the terminal event and path with a default
10-second timeout. For the specific accepted-but-flushing 702 response it
also waits for inactive status. Reconcile a timeout before issuing any new
command.

## Use the correct vendor

`client.obs.call` exposes the underlying typed baseline.
`client.call` wraps baseline calls with connection guards and lifecycle
logs. `client.callVendor` fixes the vendor to `pulsar` and unwraps
`responseData`. For scene-switch v1 use an explicit vendor envelope on an
already connected client.

```js
const { responseData } = await client.call("CallVendorRequest", {
  vendorName: "pulsar-scene-switch",
  requestType: "GetState",
  requestData: {}
})
if (!responseData?.operational || responseData.frozen) {
  throw new Error("Switching unavailable")
}
console.info(responseData.role_map, responseData.revisions)
```

Use [Prepare and Take](../../docs/PROTOCOL.md#switch-program-and-preview)
to exchange roles. A same-lane `switchLane` uses `runtimeInstanceId`,
`commandId`, `lane`, `sceneName` and `expectedSceneName`. Results keep
wire names such as `command_id` and `frame_id`. After `accepted`, wait
for `laneSwitchCompleted` or query `getResult`. Handle `noop` directly.
For a local transition supply `{ path, cutPointMs, volume, muted }` and
check `ready`. Passing `null` clears the configuration.

## Handle failures and reconnect

Listen with `on` and remove the same handler with `off`. The
[event map](src/types.ts) also includes `bitrateAdjusted`,
`recordStateChanged`, `streamStateChanged`, `studioModeStateChanged`,
`inputMuteStateChanged` and `prismLog`. Use `client.obs.on("VendorEvent", handler)`
for raw output-attempt events and the scene-switch state machine.

Guarded calls can throw `PulsarNotConnectedError`. Vendor helpers can
throw `PulsarVendorError`. Baseline request and transport errors propagate.
For explicit envelopes check `responseData` and its vendor-specific result
even after transport success. After `connectionClosed` the host must
reconnect, read state and reconcile outstanding work. `isConnected()`
tracks the socket, and `disconnect()` leaves the native process running.

See the [protocol](../../docs/PROTOCOL.md) for wire fields, effects and
limits. The [tests](tests/client.test.ts) exercise a local mock server.
