# Manage destinations and inspect worker capabilities

[plugin-main.cpp](src/plugin-main.cpp) owns the `pulsar` vendor. Use
[CallVendorRequest](../../docs/PROTOCOL.md) for all requests below.
The registry shares the [frontend's encoders](../pulsar-frontend-stub/README.md)
across destinations. Account authorization and persistent destination
configuration belong to the host.

## Start and reconcile a destination

1. Read `GetCapabilities`, `GetVideoSettings` and `GetDestinations` on
   the current worker. Choose a unique local filename for a recording.
2. Send `CreateDestination` with a name, kind and the corresponding
   settings below. Keep the returned `id` for later operations. Protect
   stream keys and avoid logging credentials or full private URLs.
3. Call `StartDestination` and inspect the response and effective
   `active` state. Check `OutputAttemptSettled` and later `OutputFailed`
   events where applicable. After a lost reply, inspect the registry
   before repeating a creation or start.
4. Verify remote playback or decode the finalized file. With
   `StartAllDestinations` or `StopAllDestinations`, check each ID separately.
5. Call `StopDestination` and wait for inactivity before `RemoveDestination`.
   Removal can force a stop after a bounded wait. Check the file if this
   happens.

| Kind | Settings |
|---|---|
| `twitch` | Provide a stream key. The worker selects the Twitch RTMPS endpoint. |
| `youtube` | Provide a stream key. The worker selects the YouTube RTMPS endpoint. |
| `rtmp_custom` | Provide an RTMP or RTMPS URL and a nonempty key. |
| `vod_local` | Use `url` for a caller-named output path. The registry can create parent directories. |

## Apply regions of interest

`SetSceneHints` takes a nonnegative `frame_id` and 1–16 `regions`.
Each region requires `top`, `bottom`, `left`, `right` and `priority`.
Use rectangles at least 16 pixels wide and high with coordinates in
0–16,384. Priority ranges from −0.3 to 0.3. An optional class can be
`text` or `background`. A malformed entry rejects the whole request.

Check `accepted`, `reason` and `applied_regions`. A registered encoder
can still lack region support. Compare encoded detail and bitrate
independently. See the [encoder patch inventory](../../docs/LIBOBS-CHANGES.md).

## Explain a bitrate or audio change

`SetVideoSettings` changes video bitrate on the shared encoder. Audio
bitrate changes require idle encoders. Resolution and frame rate are fixed
at startup. Inspect `GetAdaptiveState` before attributing a bitrate change
to a manual update.

`SetAdaptiveEnabled` controls the adaptive loop. A sampled drop ratio
above 1% reduces the current rate by 15%, bounded by a floor based on 30%
of target. After 15 stable ticks, recovery can increase the rate by 5%
up to target. Compare `BitrateAdjusted` with measured output. Every
destination sharing this encoder sees the same change.

| Question | Inspect |
|---|---|
| Which audio reached the encoder? | `GetAudioTracks`, `GetProgramAudioRoute` and `MeasureAudioTrackFlow`. Compare mixer indexes and timestamp progression. |
| Where is monitoring routed? | `GetMonitoringDeviceList` and effective readback after `SetMonitoringDevice`. |
| Is the native effect doing work? | `GetNativeEffectMetrics` for processed frames and pipeline wall time. `GetNvidiaGpuUsage` provides a separate device observation. |
| What did the worker report? | `GetDiagnostics` subject to the worker's access policy. Use [failure classes](../pulsar-output-classify/README.md) for routing errors. |

`StopLogFileWrite` stops the worker's file sink. Check `stopped` and
`already_stopped` before collecting a closed log. Keep its path and
contents private.

Use the [multi-stream probe](../../scripts/probe-multi-stream.py) for
destination creation, local recording and failed starts, the
[adaptive probe](../../scripts/probe-adaptive.py) for rate control and
[operations](../../docs/OPERATIONS.md) for end-to-end checks.
