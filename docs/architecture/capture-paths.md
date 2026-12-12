# Choose a capture path

Choose the input first, then decide where to apply appearance. A physical
device can feed multiple scenes. A source filter changes every use of that
source, while a scene-owned layer can have its own crop, mask and blend.

| Need | Use | Verify |
|---|---|---|
| Camera, window or media | A registered native input selected through the [protocol](../PROTOCOL.md) | Enumerate the kind and device, then check live dimensions, motion and recovery after signal loss. |
| Web content such as a Solar page | [Browser source](../../plugins/pulsar-browser/README.md) in a CEF-enabled runtime | Verify `browser_source`, the helper and a visible page change in the target mix. |
| A vignette on every use of one camera | [Camera effects](../../plugins/pulsar-camera-effects/README.md) | Compare both lanes and check bypass and alpha. |
| Different framing, paint or group masks per scene | [Capture effects](../../plugins/pulsar-capture-effects/README.md) on scene-owned items | Match item IDs, scene UUID, generation and accepted plan. Verify the layer order and output pixels. |
| A timed Studio feed on Windows | [Continuum input](../../plugins/pulsar-continuum/README.md) | Match canvas and clock, drain the input and compare encoded picture and audio timing. |
| Replace the single page in an existing managed integration | [Scene source](../../plugins/pulsar-scene-source/README.md) | Expect a sweep across scenes and an immediate channel 0 rebind. |

## Prepare a composed scene

1. On the authenticated worker check `GetInputKindList` and the `pulsar`
   vendor's `GetCapabilities`. Keep the existing Program route while you
   confirm the physical Preview lane using `pulsar-scene-switch` / `GetState`.
2. Resolve the host scene and item IDs on that worker. Reuse the intended
   source, then commit the scene's appearance. For staged group composition,
   `preserveDirect` keeps a direct item visible until the group is admitted.
3. If a group commit reply is lost, call `ReadGroupComposition` with the
   runtime and scene. Compare the generation, hash and scene identity before
   retrying. An accepted plan can still contain a blank or stale input.
4. Check a changing pattern in Preview and verify Program stayed unchanged.
   Follow the [switch authority](switch-authority.md) for a Take. Match
   `TakeCommitted` with the actual Program image, audio and destination.
   Check the new Preview lane before editing again.

## Protect existing single-page integrations

`SetCaptureSource` removes managed items from **all** frontend scenes and
binds the current scene to Program. Keep it out of per-layer edits and
Preview preparation. When migrating a caller, compare source lifetime,
visibility, order, effects, page audio and pixels before and after the
switch. Exercise a failed load and recovery in a disposable worker first.
