# Pulsar host protocol

Pulsar 5.0.1 exposes obs-websocket v5 with RPC version 1. Start with
[embedding](PRISM-EMBEDDING.md) to own a process or the
[TypeScript client](../packages/pulsar-client/README.md) to control one.
Use [operations](OPERATIONS.md) to verify actual media and output.

## Connect and discover

1. Obtain the session endpoint and password from the launcher or the
   private `PULSAR_READY ws=ws://127.0.0.1:<port> password=<password>` line.
   Use IPv4 loopback explicitly. Windows startup allocates a free loopback
   port without a valid `PULSAR_PORT`. A client's 4455 default can miss it.
2. On Hello, compute `secret = Base64(SHA256(password + salt))` then
   `authentication = Base64(SHA256(secret + challenge))` using UTF-8 input
   and raw hash bytes. Send Identify with `rpcVersion` 1 and the required
   event subscriptions. Wait for Identified. The SDK defaults to `0x7ff`.
3. Call `GetVersion` and inspect `availableRequests`. The
   [coverage inventory](../scripts/contracts/capability-coverage.json)
   uses **137 v5 request types** as its denominator. Discover the actual
   request set per process. A registered handler can still refuse work.
4. Call `GetCapabilities` through the `pulsar` vendor. For input kinds
   also check `GetInputKindList`. Confirm a requested effect through a
   readback, terminal event or media sample as appropriate.

The [bootstrap](../plugins/pulsar-headless/main.cpp) seeds the WebSocket
config before module load. An unset or empty `PULSAR_PASSWORD` requests a
new secret per launch. Reuse credentials only for the same live session.
The default listener binds `127.0.0.1`. `PULSAR_WS_BIND` overrides that
address at boot. The launcher assumes loopback. Keep the listener local and
keep the credentials, configuration and raw native output private.

## Route requests and events

Use baseline requests for scenes, inputs, filters, scene items, recording,
replay and singleton streaming. The [request table](../plugins/pulsar-websocket/src/requesthandler/RequestHandler.cpp)
lists the handlers. Vendor calls use baseline `CallVendorRequest` with
the following request data.

```json
{
  "vendorName": "pulsar",
  "requestType": "GetCapabilities",
  "requestData": {}
}
```

Read the outer request status first. On success inspect the vendor's
`responseData` for an error, rejection or pending result. Subscribe to
`VendorEvent` before sending a command. Match `vendorName`, `eventType` and
the identity fields in `eventData`. Replies and events can overlap.

| Vendor | Scope | Client access |
| --- | --- | --- |
| [`pulsar`](../plugins/pulsar-multi-stream/src/plugin-main.cpp) | Capabilities, destinations, encoder settings, audio, diagnostics | Typed namespaces or `client.callVendor` |
| [`pulsar-scene-switch`](../plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp) | Prepare and exchange Program and Preview roles, bind Preview composition | Explicit vendor call |
| `pulsar-transitions` | Local media configuration, same-lane switches and Preview cover | `client.transitions` plus explicit calls for Preview cover |
| [`pulsar-scene`](../plugins/pulsar-scene-source/src/plugin-main.cpp) | Managed capture replacement | Explicit vendor call |
| [`pulsar-capture-effects`](../plugins/pulsar-capture-effects/README.md) | Appearance, object blend and group composition when loaded | Explicit vendor call |

The SDK's `callVendor` fixes `vendorName` to `pulsar`. Use
`client.call("CallVendorRequest", envelope)` for other vendors.
Baseline field names generally use camelCase. Preserve the exact wire
names below when bypassing [SDK conversion](../packages/pulsar-client/src/wire.ts).

## Switch Program and Preview

Orion admits the intent. Pulsar commits the physical role exchange.
`Prepare`, `Take` and `Abort` are **not** top-level obs-websocket requests.
Send the complete [v1 command](../scripts/contracts/scene_switch_v1/schema.json)
as `requestData` to `pulsar-scene-switch` with the matching `requestType`.
`Dispatch` reads `command_type` from the same envelope. See the
[examples](../scripts/contracts/scene_switch_v1/fixtures/examples.json)
and [switch authority](architecture/switch-authority.md).

| Step | Host action | Required observation |
| --- | --- | --- |
| 1 | Call `GetState` with an empty object. | Capture `runtime_instance_id`, `state`, `revisions`, `role_map` and `server_seq`. Stop writes if `frozen` or `operational=false`. |
| 2 | Send `Prepare` with the current Preview `target.lane_id`, `target.scene_id` and `timeout_ms`. | `PrepareAccepted` advances `preview`. Wait for a matching `PreviewReady` backed by a rendered frame and PTS. |
| 3 | Send `Take` with a fresh `command_id`, the same `intent_id`, `prepared_command_id`, updated revisions and `timeout_ms`. | `TakeAccepted` freezes Preview. `TakeCommitted` exchanges roles and advances `program` and `role_map`. Check the actual `frame_id` and `pts_ns`. |
| 4 | To cancel a pending Take, send `Abort` with `take_command_id` and `reason`. | `TakeAborted` preserves the map. A boundary callback can win the race. Reconcile `TAKE_NOT_PENDING` against the terminal event and current map. |

Use `contract` = `pulsar.scene-switch.v1`, `schema_version` = 1 and
`message_type` = `command`. Each command includes `command_type`,
`command_id`, `intent_id`, `runtime_instance_id` and `expected_revisions`
with `program`, `preview` and `role_map`. Optional `expected_server_seq`
guards against gaps. Prepare and Take timeouts are 1–60,000 ms. Abort
reasons are `operator`, `timeout`, `shutdown` or `superseded`. Re-read state
after `REVISION_STALE`, `SERVER_SEQ_STALE` or a lost response.

Within a runtime the adapter hashes normalized command JSON with SHA-256.
An identical command ID and payload replay the stored response. A changed
payload yields `IDEMPOTENCY_CONFLICT`. Replay of acceptance alone cannot
establish completion. Monitor `idempotency_cache_entries` against
`idempotency_cache_capacity`. The 4,096-entry store retains known outcomes
without eviction and refuses new commands at capacity. Plan a controlled
restart. A frozen adapter can leave the committed Program route active.

### Choose a transition

Cut is the default. With no host media configured, set
`PULSAR_DUAL_LANE_TRANSITIONS=1` at launch to use a selected OBS Fade or
Stinger for a Take. The OBS transition duration range is 50–20,000 ms.
Supply an absolute `PULSAR_STINGER_ASSET` for an operator-selected Stinger.
There is no default media file. Check transition logs for fallback,
interruption and actual duration. A callback timestamp alone cannot locate
a decoded frame or establish receiver latency.

The separate `pulsar-transitions` configuration takes precedence on Take
and does not require the OBS selection flag. Start with its own `GetState`.
For every other request include that `runtime_instance_id`. The
[configuration parser](../plugins/pulsar-frontend-stub/src/pulsar-media-transition-config.cpp)
accepts an absolute local WebM or MP4 path. URLs and UNC paths are refused.

```json
{
  "vendorName": "pulsar-transitions",
  "requestType": "Configure",
  "requestData": {
    "runtime_instance_id": "replace-with-current-id",
    "config": {
      "path": "C:/Broadcast/Media/cover.webm",
      "cut_point_ms": 500,
      "volume": 0.5,
      "muted": false
    }
  }
}
```

Set an integer cut point of at least 1 ms strictly inside the media.
Choose an opaque point. Volume ranges from 0 to 1 and defaults to 1.
`muted` defaults to false. Check `operational`, `busy`, `configured`,
`ready` and `readiness_error`. [Readiness](../plugins/pulsar-frontend-stub/src/pulsar-media-transition.cpp)
requires a readable, decoded asset with dimensions and duration.
`transition_duration_ms` includes a 250 ms completion tail and cannot exceed
20 seconds. A configured asset that cannot prepare can block the Take.
`Clear` takes only the runtime ID and removes the configuration when idle.

### Change one lane or cover Preview

- `pulsar-transitions.SwitchLane` takes `command_id`, `lane_id` (`A` or
  `B`), `scene_name` and `expected_scene_name` alongside the runtime ID.
  It changes a scene within a physical lane while preserving roles. Check
  `SCENE_MISMATCH`, `LANE_ALIAS` and `TRANSITION_BUSY` before retrying.
  `noop` is terminal. After `accepted` wait for `LaneSwitchCompleted` or
  query `GetResult` with the runtime and command IDs. Handle `completed`,
  `aborted` or `failed`. The vendor's `Abort` can report `aborting`.
  This separate store admits 1,024 lane outcomes per runtime.
- `pulsar-scene-switch.SetPreviewComposite` uses `enabled` and optional
  `scene_name` outside the v1 envelope. The admissible composite follows
  Preview's current lane, `ZabLaneAComposite` for A or `ZabPreviewComposite`
  for B. Check `ok` and `source_name` or `error`.
- For a Preview-only cover, call `pulsar-transitions.BeginPreview` with
  runtime and command IDs. Poll `GetPreviewResult` for `covered` before
  reconciling the live composite. Send `EndPreview` with the same IDs and
  `abort=false` to play and reveal the update, or `abort=true` to cancel.
  Poll for a terminal result. Early release can return `PREVIEW_NOT_COVERED`.
  The cover keeps Program independent.

## Read the capability manifest

`pulsar.GetCapabilities` returns `version` and `capabilities`, plus
`encoders`, `active_encoder` and available bitrate limits. Read
`applicability` for each entry. `live` permits runtime changes subject to
state checks, `boot-fixed` requires a launch choice and `read-only` reports
observations. Treat absent fields as unknown. Inventories often use
`values` arrays of objects with a `value` property. Restrict host choices
to supported values within the host's own policy.

| Entries | Interpretation |
| --- | --- |
| `encoders`, `active_encoder`, `encoder_families` | Registered and selected families. Inspect each family's declared presets, profiles, rate controls, keyframe interval and bitrate bounds. A registered encoder can still fail initialization. |
| `video_bitrate`, `audio_bitrate` | Read `min`, `max`, `step` or discrete `values` where supplied. |
| `source_kinds`, `filters`, `destination_kinds` | Available types. Check a selected source or filter with real frames. |
| `graphics_adapters`, `output_scales`, `video_colorimetry` | Read `active_index`, admitted sizes for `canvas` and the effective color space, format and range. Avoid inferring arbitrary downscales. |
| `audio_monitoring`, `audio_tracks`, `audio_sample_rate`, `audio_speaker_layout` | Monitoring availability, selection, bound tracks, Hz, layout and channels. |
| `record_container`, `record_markers` | Selected container and whether `split_file` or `add_chapter` is available. |
| `nv_filters` | Inspect `module_loaded` and the relevant SDK's `usable` flag. A designated directory, DLLs, models and a readable qualifying version are separate checks. |

## Configure outputs

### Singleton stream and destinations

Configure the baseline singleton with `SetStreamServiceSettings` using
`streamServiceType` = `rtmp_custom` and `streamServiceSettings` containing
an explicit `server` and nonempty `key`. Prefer RTMPS. The handler rejects
`rtmp_common`. The boot placeholder has no destination. `StartStream` can
fail with `OutputNotRunning` (501) when no usable service is bound.

For multiple destinations use the `pulsar` registry. `CreateDestination`
accepts `kind`, optional `name` and the fields below. Read back the returned
`id` through `GetDestinations`. Keep keys private.

| Kind | Required fields |
| --- | --- |
| `rtmp_custom` | `url` starting with `rtmp://` or `rtmps://` and a nonempty `key` |
| `twitch` or `youtube` | `key` only for routing. Pulsar pins the RTMPS ingest. |
| `vod_local` | Local MP4 path in `url` |

Use `StartDestination`, `StopDestination` and `RemoveDestination` with
`id`. Inspect `started`, `stopped` or `removed`. Check each destination
after `StartAllDestinations` or `StopAllDestinations`. Compare `enabled`
(intent) with `active` (output state). Allow asynchronous connection and
muxer finalization.

For baseline `StartOutput`, `StopOutput` and `ToggleOutput` read back
`GetOutputStatus`. `outputActive` and `outputReconnecting` can both be true.
Check byte and frame progress and verify remote receipt separately.
A refused stop can return `OutputRunning` (500).

### Observe attempts and failures

Read raw `pulsar` vendor events. Use `session` to correlate with the
`PULSAR_SESSION` line. Protect `last_error` before forwarding diagnostics.

- `OutputAttemptSettled` identifies `output`, `destination`, `attempt`,
  `outcome`, `code`, `duration_ms` and `last_error`. A `live` outcome omits
  `reason_class`. A `failed` outcome describes a failed start attempt.
- `OutputFailed` reports an unexpected loss after activation with
  `phase=active`, `output`, `code`, `reason_class` and `last_error`.
  Handle deliberate stops through the output lifecycle.
- Classify failures using `auth_rejected`, `ingest_unreachable`,
  `ingest_dropped`, `encoder_failed`, `config_rejected`,
  `disconnected_local` or `unknown`. Inspect the reported state before
  retrying. Never infer successful delivery from the absence of an event.

## Record and replay

`StartRecord` drives `PulsarRecord`. Wait for `RecordStateChanged` and
read `GetRecordStatus`. Pause with `PauseRecord` or `ToggleRecordPause`
only after `outputTotalFrames > 0`. An inactive recorder can return 501
and a missing first video frame can return 604. Use `ResumeRecord` to resume.

`SplitRecordFile` arms a split while recording. Wait for the next keyframe
and `RecordFileChanged.newOutputPath`. The singleton uses `ffmpeg_muxer`,
which lacks `add_chapter`. `CreateRecordChapter` is unsupported.

Subscribe before sending `StopRecord`. A successful response includes
`outputPath`. A stop accepted but still flushing after two seconds reports
702 with a specific pending-stop comment. **Do not send a second stop.**
Collect the `STOPPED` event's path and confirm `GetRecordStatus.outputActive`
is false. Other 702 errors require investigation. The
[client recorder](../packages/pulsar-client/src/record.ts) handles both
event orders and the pending-stop case. Verify the finalized file by decoding it.

`PulsarReplay` shares encoders. Arm it with `StartReplayBuffer` when its
encoders are active. Read `GetReplayBufferStatus` after starting, stopping
or using `ToggleReplayBuffer`. Use `SaveReplayBuffer` and check
`GetLastReplayBufferReplay.savedReplayPath` against the expected new file.
Call `StopReplayBuffer` before shutting down the source encoders.

To edit past input orders and recompute a variant, launch the separate
[Continuum replay tool](trinity/continuum-replay.md). The host exchanges
timeline commands and connector callbacks over that child's standard
streams. The OBS replay buffer requests above save encoded media.

## Inspect audio

`GetProgramAudioRoute` exposes `route_id=program-common`,
`route_name=ProgramAudio` and `cut_audio_policy=common-program-route-unchanged`.
A Cut exchanges video roles and leaves this route intact.
Preview audio and AFV (audio-follow-video) are unsupported.

1. Check `observed`, `stable` and any `route_error`. Inspect `sources` and
   each output's slots and `audio_matches_route` against `audio_identity`.
2. Check `tracks` for encoder-bound mixers, sample counts, `pts_monotone`,
   `pts_regressions` and the bounded `pts.series_ns` series. Require samples
   before inferring continuity. Check the recorded audio independently.
3. Use `GetAudioTracks` for the `stream`, `record` and `replay` slot maps.
   Track numbers are mixer indexes plus one. Slot position follows the
   configured list. `SetInputAudioTracks` rejects explicit enables outside
   the observable streaming encoder mask. Input routing alone cannot
   establish consumption.
4. `MeasureAudioTrackFlow` samples all six mixes for `duration_ms`
   (50–2,000, default 300). Inspect `frames`, `peak` and `encoder_bound`
   when present. `GetMonitoringDeviceList` enumerates playback devices.
   `SetMonitoringDevice` takes `device_id` and returns the binding read back
   from libobs. Check audibility at the endpoint.

## Tune and diagnose the running engine

| `pulsar` request | Inputs and readback |
| --- | --- |
| `GetVideoSettings` | Read `width`, `height`, `fps`, `video_encoder`, `video_preset`, `video_profile`, `video_rate_control`, `video_keyint_sec`, `video_bitrate` and `audio_bitrate`. |
| `SetVideoSettings` | Supply `video_bitrate` or `audio_bitrate` in kbps. Check `changed` and `audio_tracks_updated`. Audio changes require idle encoders. Identity and dimensions are fixed at boot. |
| `GetAdaptiveState` | Compare `target_kbps`, `current_kbps` and `floor_kbps` with `last_drop_ratio`, `stable_ticks` and `adjustments_total`. |
| `SetAdaptiveEnabled` | Send `enabled`. Disabling preserves the applied bitrate. Re-enabling restarts the stability window. |
| `GetDiagnostics` | Optional `max_lines` is capped. Read per-level counts, `outputs` and `destinations`. Log path and recent warning/error content are restricted to loopback. |
| `StopLogFileWrite` | Stops the file sink until restart. Check `stopped` and `already_stopped`. |
| `GetNvidiaGpuUsage` | Check `available` and `reason` before using `devices`. Utilization is scoped to the whole device. |
| `GetNativeEffectMetrics` | Send `sourceName` and `filterName`. When available, inspect `processedFrames`, `lastProcessingMs`, `imagesAllocated` and `processingStopped`. Timing measures native pipeline wall time. |

The adaptive worker samples every two seconds. Above 1% drops it multiplies
the bitrate by 0.85 down to its floor (normally 30% of target). After 15
stable ticks it can increase by 5% up to target. `BitrateAdjusted` reports
`bitrate`, `target`, `floor`, `drop_ratio` and `reason` (`drops` or `recovery`).

### Program encoder scene hints

Use one producer for `pulsar.SetSceneHints`. Example request data follows.

```json
{
  "frame_id": 42,
  "regions": [
    {"left": 32, "top": 32, "right": 300, "bottom": 96, "priority": 0.1, "class": "text"}
  ],
  "cut": false,
  "complexity": 0.1
}
```

Use a nonnegative, nondecreasing frame ID and 1–16 regions. Integer
coordinates must fit the encoder within 0–16,384 and span at least 16
pixels per side. Keep priority within ±0.3. Optional classes are `text`,
`background` or the empty string. Optional complexity ranges from zero to
one. Refresh static hints inside the [500 ms lifetime](../plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h).
Inspect `accepted`, `applied_regions` and `reason`. Hints cannot commit a
Take or independently force an IDR.

## Browser sources and managed replacement

Use [capture paths](architecture/capture-paths.md) to select the source
workflow. Author independent inputs with `CreateInput`, `SetInputSettings`
and scene-item requests. After `RemoveInput` verify the scene items have
also disappeared. Treat browser pages as content with webpage control
pinned to None.

Reserve `pulsar-scene.SetCaptureSource` for replacing a managed capture.
It removes managed capture items across scenes. Send `kind=browser_source`,
a nonempty `url` and optional `width`, `height`, `fps`, `reroute_audio`
and `css`. Defaults are 1920×1080 at 60 fps with audio rerouting off.
Check `removed_prior` and inspect decoded output. `GetCaptureSource`
returns the managed descriptor and `last_change_unix`. Before replacement
it reports `window_capture` and zero, even when no real window is captured.
The managed browser keeps `shutdown` and `restart_when_active` false.
A replacement creates a fresh browser instance.

For an installed `pulsar-capture-effects` vendor, the write requests are
`CommitAppearance`, `CommitObjectBlend` and `CommitGroupComposition`.
Use `ReadGroupComposition` to inspect the group and `ResetGroupComposition`
to clear it. Follow the [module contract](../plugins/pulsar-capture-effects/README.md)
for generation checks and supported geometry.

## Launch settings

All values are process environment strings. Use the
[embedding guide](PRISM-EMBEDDING.md) for runtime identity, leases,
directories, credentials and ports. Check effective settings after startup.

| Variable | Selection |
| --- | --- |
| `PULSAR_FPS` | 24, 25, 30, 48, 50, 60, 120 or 144. Default 60. |
| `PULSAR_RESOLUTION` | `WIDTHxHEIGHT` up to 7680×4320. Default 1920×1080. |
| `PULSAR_CAPTURE_WINDOW` | Window descriptor `<title>:<class>:<exe>`. An unconfigured source can produce black frames. |
| `PULSAR_VIDEO_ENCODER` | `x264` (default), `nvenc`, `qsv`, `amf` or `auto`. Check for software fallback. |
| `PULSAR_VIDEO_BITRATE` | 200–50,000 kbps. Default 6,000. |
| `PULSAR_VIDEO_PRESET`, `PULSAR_VIDEO_PROFILE`, `PULSAR_VIDEO_RATE_CONTROL`, `PULSAR_VIDEO_KEYINT_SEC` | Use advertised family values. Keyframe interval is 0–20 seconds, default 2. |
| `PULSAR_NVENC_LOW_LATENCY` | NVENC ULL tuning by default. Explicit `0` selects HQ. Independent of experimental drain and async settings. |
| `PULSAR_AUDIO_TRACKS` | 1–6 audio encoders, default 1. |
| `PULSAR_AUDIO_BITRATE`, `PULSAR_AUDIO_BITRATE_<n>` | 32–512 kbps. Default 160 with per-track overrides. |
| `PULSAR_STREAM_AUDIO_TRACKS`, `PULSAR_RECORD_AUDIO_TRACKS`, `PULSAR_REPLAY_AUDIO_TRACKS` | Comma-separated one-based tracks per output. Default track 1. |
| `PULSAR_DESKTOP_AUDIO_DEVICE_ID`, `PULSAR_PROCESS_AUDIO_NAME`, `PULSAR_MIC_DEVICE_ID` | Desktop device defaults to `default`. Opt into process loopback by executable name and microphone by device ID. |
| `PULSAR_RECORD_DIR`, `PULSAR_RECORD_CONTAINER` | Defaults to `recordings` under the runtime directory and `mp4`. `mkv` applies to singleton recordings and splits. |
| `PULSAR_REPLAY_MAX_TIME_SEC`, `PULSAR_REPLAY_MAX_SIZE_MB` | Replay limits default to 30 seconds and 512 MB. Ranges are 10–300 and 16–8,192. |
| `PULSAR_ADAPTIVE_BITRATE` | Enabled by default. Set `off` to start disabled. |
| `PULSAR_OUTPUT_VERIFY_MS` | Short output verification window of 0–2,000 ms, default 250. Recording finalization has its own deadline. |
| `PULSAR_DUAL_LANE_ENABLED`, `PULSAR_DISABLE_DUAL_LANE` | Dual-lane selection and rollback. Check operational state before issuing commands. |
| `PULSAR_DUAL_LANE_TRANSITIONS`, `PULSAR_STINGER_ASSET`, `PULSAR_NATIVE_STINGER` | OBS transition selection, optional local media and independent native Stinger control. See [transition selection](#choose-a-transition). |
| `PULSAR_STUDIO_PIPE`, `PULSAR_STUDIO_CLOCK`, `PULSAR_STUDIO_INTRA` | Studio input, shared show identifier and all-IDR selection. See [Trinity](trinity/README.md). |

### Trace selection

A trace requires `PULSAR_TRACE_PATH`, a valid runtime identity,
`PULSAR_BUILD_REVISION`, `PULSAR_TRACE_HOST` and `PULSAR_TRACE_GPU`.
Pair `PULSAR_TRACE_PRODUCER_TOPOLOGY` with `PULSAR_TRACE_PRODUCER_COUNT`.
Use `single_lane_reference` with 1 or `dual_lane_ab` with 2. Invalid
metadata can disable tracing. Check the trace and adjacent manifest.
`PULSAR_TRACE_SIGNALS` accepts `all`, `none` or a comma-separated subset
of [signal names](../plugins/pulsar-frontend-stub/include/pulsar-runtime-telemetry-signals.h).
For example, `program,preview,encoder_frame_ready` selects three signals.
Treat `PULSAR_TRACE_PACKET_CONTENT` as an explicit diagnostic option.
A producer trace alone cannot verify remote arrival.

For return transport, hardware experiments and verification
procedures consult [operations](OPERATIONS.md) and
[development](DEVELOPMENT.md). Keep keys and raw traces private.
