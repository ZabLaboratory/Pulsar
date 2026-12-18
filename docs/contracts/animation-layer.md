# Host-owned animation layer

The owner is `packages/pulsar-client/src/animation-layer.ts`. The helper composes a
trusted local page as one browser input shared by the requested existing scenes.
Solar renders LSML in that page. Hosts can use the layer for an alert, a manual
animation or a transition. The host chooses the target scenes and admits each
playback. This helper changes no Program/Preview role or scene selection.

```ts
import { randomUUID } from "node:crypto";
import { mountAnimationLayer } from "@clodocapeo/pulsar-client";

const layer = await mountAnimationLayer(runtime.client.obs, {
  inputName: `ZabOverlay:motion:${randomUUID()}`,
  sceneNames: ["ZabPreviewComposite"],
  url: "http://127.0.0.1:39101/motion/run?ticket=host-owned",
  width: 1920,
  height: 1080,
  muted: true,
  volume: 1,
});

// After the host has verified page readiness and actual output frames:
await layer.verify();
// Trigger and await playback through the host's own bounded protocol.
await layer.dispose();
```

The URL must resolve syntactically to HTTP `127.0.0.1` with an explicit port and
no credentials or fragment. The helper does not fetch it. Redirects, child
resources, page trust and the server's lifetime remain host responsibilities.
Use a private URL per retained player and a fresh UUID name. A retained player
may reuse its URL across commands with its own correlation and admission protocol. The host must prevent
automatic playback until the page and graph are ready, and retire expired URLs.

The engine must expose `browser_source`, input UUIDs and the standard WebSocket
v5 source/item APIs. Requests use the input UUID returned by `CreateInput` and
item IDs returned by `CreateInput`/`CreateSceneItem`. The existing capture manager
and scene switch continue to own their respective inputs and roles. No native OBS
patch is required for this client API. `webpage_control_level` is zero. Browser
updates keep the page loaded while invisible. CSS supplies a transparent surface
and a fixed 60 fps clock. A fixed frame rate is configuration, not measured output.

All target scenes must already exist, with 1–16 distinct names. The helper creates
items disabled, then sets canvas fitting, topmost item order, locking and audio
before enabling the items, unless standby is requested. The same browser input is referenced by every target.
These graph requests are sequential WebSocket operations, without an atomic
visibility guarantee across scenes. Prepare and keep the page transparent during
mount and cleanup. The host must exclude concurrent composition mutations when
it needs stable layer order. It may re-run `verify` before triggering playback.

`verify` checks ownership by name and native UUID, browser settings, gain, mute,
audio monitoring, item IDs, expected enabled/locked state, active topmost order
and transform. Disabled retained references need not remain topmost. A
successful return establishes graph state. The host must separately observe a
rendered acknowledgement for the exact document and playback before accepting a
transition cover. Page loading, Vision rendering, alpha correctness and physical
frame timing are not established by this API. Orion's existing Take authorization
and the [media switch contract](configurable-transitions.md) retain their authority.

The native browser source supports `reroute_audio`, which puts browser audio in
the OBS graph. The helper enables that mode, applies the requested gain/mute and
turns monitoring off. Readback failure rejects mounting. A Preview-only animation
must be muted. An alert shared across Program scenes uses one audio source, with
its actual Program route qualified by the host. This readback does not establish
sample timing or audibility in a recording. The page must avoid playing to the OS
audio device or mixing an additional copy of the same cue.

After a failure with a known input UUID, rollback removes only that input, including
its scene references. `dispose` is idempotent and concurrent calls share one
pending removal. An absent input is already disposed. A replaced or renamed input
is retained and reported as `ANIMATION_OWNERSHIP_CHANGED`. A failed removal may be
retried explicitly after readback. A rejected or lost CreateInput response cannot
establish ownership. The helper performs no name-based deletion in that case.
The host must reconcile the possible orphan from its own request/UUID evidence.
It must also bound transport calls, cancel playback and dispose layers when
stopping, superseding or recovering an animation.

The [client tests](../../packages/pulsar-client/tests/animation-layer.test.ts) exercise
placement, audio, input ownership, invalid targets, drift and partial rollback.
Physical browser output and the complete Prism/Solar lifecycle need separate
integration qualification in an isolated runtime.

## Retained player routing

Pass `standby: true` and `sceneNames: ["Default"]` to create a silent disabled
anchor while the browser loads. `shutdown: false` and `restart_when_active: false`
preserve page lifetime while no animation is visible. The page must also keep
its first and last frames transparent and own an idle clock.

```ts
await layer.route({sceneNames: ["ZabLaneAComposite"], volume: 0.6, muted: true});
// Render the admitted animation and wait for its transparent final frame.
await layer.route({sceneNames: [], volume: 0, muted: true});
// The same input UUID remains available for the next command.
await layer.dispose();
```

`route` snapshots the request and serializes it with `verify` and `dispose`.
It first mutes and disables its known items, adds missing references to existing
requested scenes, restores fitting/locking/topmost order, enables only the
requested references, then applies audio and verifies. Empty routing always
forces mute. Other sources and their properties are never changed. Disabled
references remain retained and do not claim the top of the scene stack.

Each route rereads the scene list and reference UUIDs. Deleted scenes and missing
references are reconciled, including newly recreated scenes under the same name,
when the input itself still exists. Replacing the input or adding another source
under the same name causes refusal. A failed route attempts a silent parked state
and reports both failures if parking also fails. The caller must handle failure
and may explicitly dispose/recover after readback. The sequence does not provide
an atomic graph transaction against an independently mutating compositor.

No navigation, document change or reload occurs during routing. Page readiness,
actual transparent output and Preview/Program role authority remain host-owned.
The retained source is disposed on runtime retirement or shutdown by the host.
