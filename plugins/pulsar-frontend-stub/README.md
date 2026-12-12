# Headless frontend and production control

This static library supplies the libobs frontend callback table inside the
worker. [The controller](src/pulsar-frontend-stub.cpp) owns scene routing,
encoders, singleton outputs, return bindings and the two vendors below.
[Headless](../pulsar-headless/README.md) calls `pulsar_frontend_init` before
module load and `pulsar_frontend_finished_loading` after factories register.
Shutdown emits frontend exit events while callbacks are still installed.
The worker checks `pulsar_frontend_cleanup_succeeded` before libobs teardown.

## Take a prepared scene

Use `CallVendorRequest` with `pulsar-scene-switch` and the
[scene-switch contract](../../scripts/contracts/scene_switch_v1/README.md).
The host admits the intent. In a coordinated Prism deployment, Orion
handles that decision. The frontend owns the effective role map and
`TakeCommitted`.

1. Read `GetState` and match the runtime and expected revisions. Physical
   lanes A and B keep their producers active. Program aliases the main
   canvas and Preview has a separate mix.
2. `Prepare` stages the candidate on Preview. Wait for `PreviewReady` and
   check the rendered content. The `Dispatch` adapter also reaches the
   command handler.
3. `Take` freezes the candidate and queues the frame-boundary change.
   Check the committed frame, presentation timestamp and role map. The
   encoder and return outputs retain their video bindings.
4. `Abort` or a timeout can cancel a pending swap. Reconcile state if the
   frame callback may have won. A frozen controller can keep Program live
   while declining new work.

Reuse a command ID only for the same normalized payload in the same runtime.
Conflicting reuse is refused. The cache holds 4,096 outcomes and refuses
new IDs at capacity. Plan worker rotation before exhaustion.

`SetPreviewComposite` requires a boolean `enabled`. When enabled it
selects the current physical Preview composite. Lane A uses
`ZabLaneAComposite` and B uses `ZabPreviewComposite`. Omitting
`scene_name` follows the current Preview lane. An explicit wrong lane,
a Program alias or a pending Take prevents rebinding. Disabling restores
the current Preview root. The [routing probe](../../scripts/probe-preview-composite-routing.py)
checks both directions and Program stability.

## Configure transitions

Cut is the default. `PULSAR_DUAL_LANE_TRANSITIONS=1` permits Fade and
Stinger composition before final role exchange. `PULSAR_NATIVE_STINGER`
controls a separate compatibility path.

The [configurable media](../../docs/contracts/configurable-transitions.md)
vendor `pulsar-transitions` accepts `Configure`, `Clear` and `GetState`.
[Configuration validation](src/pulsar-media-transition-config.cpp) precedes
[WebM decoding and media audio](src/pulsar-media-transition.cpp). No media
asset is selected automatically. `SwitchLane` and `GetResult` cover a
same-lane change that leaves the role map in place.

For in-place Preview preparation, first bind the correct composite and
check that no Take or prepared switch is pending. `BeginPreview` uses a
[captured frame](src/pulsar-preview-frame.cpp) to cover the update. Keep
`runtime_instance_id` and `command_id` consistent across the operation.
Use `EndPreview` with `abort` false to signal readiness or true to cancel.
Check `GetPreviewResult` for the outcome. The separate `Abort` request
targets a lane switch. The [Preview probe](../../scripts/probe-preview-transition.py)
and [media probe](../../scripts/probe-configurable-transition.py) exercise
these separate operations.

## Trace the outgoing media

- The video encoder family, resolution and frame rate are selected at boot.
  Check the selected family after fallback. The [registry](../pulsar-multi-stream/README.md)
  shares compression across destinations and exposes live bitrate controls.
- `PULSAR_TAKE_IDR_MODE` selects `off`, `patch62` for the
  [keyframe callback](../../docs/LIBOBS-CHANGES.md), or `reconfigure` for
  NVENC. With no selector, the default is `off` unless
  `PULSAR_TAKE_IDR_RECONFIGURE=1` selects reconfiguration. Inspect the
  encoded picture to establish keyframe alignment.
- `PULSAR_AUDIO_TRACKS` creates one to six AAC encoders. The stream,
  recording and replay track lists select output slots. `GetProgramAudioRoute`
  exposes the common route, source identities and mixer timestamps.
  Channel 0 carries the mutable video root and is omitted from the common
  audio inventory. Preview audio and audio-follow-video are unsupported.
- Program and Preview returns carry video only. The compatibility virtual
  camera has its own output. Replay needs active encoders. Observe stop
  completion and decode a file before reporting a usable recording.
- For a dedicated Windows [Studio input](../pulsar-continuum/README.md),
  `stampStudioPacket` resolves encoded content time to the Studio tick.
  For H.264 keyframe markers, set `PULSAR_STUDIO_INTRA=1` and supply a
  shared show ID of 16 lowercase hexadecimal characters through
  `PULSAR_STUDIO_CLOCK`. Keep this dedicated profile separate from
  ordinary Program.

Follow the [audio contract](../../docs/contracts/program-audio.md) and
use the [Program audio probe](../../scripts/probe-program-audio.py) to
check route continuity and the [operations guide](../../docs/OPERATIONS.md)
to distinguish a local commit, encoded output and remote delivery.
