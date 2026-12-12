# Program audio during a switch

A camera cut changes the video on Program. It leaves the common audio mix connected. If the presenter should keep talking over a replay, keep the microphone in that mix. A host that needs a separate cue mix must provide it independently.

## Producer and gateway

| Boundary | What to check |
| --- | --- |
| [Frontend](../../plugins/pulsar-frontend-stub/include/pulsar-program-audio.h) | The encoder uses the `ProgramAudio` bus with `route_id=program-common`. Its cut policy is `common-program-route-unchanged`. |
| [Gateway](../../plugins/pulsar-multi-stream/src/plugin-main.cpp) | Request `GetProgramAudioRoute` through the `pulsar` vendor. Read `audio_matches_route` for each reported attachment and inspect `route_error` on mismatch. |
| [Client](../../packages/pulsar-client/src/audio.ts) | Respect `preview_audio_supported=false` and `afv_supported=false`. Disable both Preview listening and audio-follow-video controls for this route. |

## Switching and recovery

1. Read the route and output state before preparing Preview. Record the session identity and initial timestamps.
2. Change the Preview video. Check that the encoder stays on the common route through Prepare, Take and Abort. An audible transition clip has its own gain and mute settings in the [media contract](configurable-transitions.md).
3. After a reconnect, read both the [switch state](../../scripts/contracts/scene_switch_v1/README.md) and audio state again. Start a new timestamp baseline when the process changes. Hold further Takes on a mismatch. Keep the known good output or use the rehearsed fallback.

## Verify the recording

Use [probe-program-audio.py](../../scripts/probe-program-audio.py) to exercise cuts. Inspect `pts.series_ns`, `pts_regressions` and the per-output attachment. A monotone timestamp sequence can still contain silence. Decode the audio tracks, listen for a sustained tone across each switch, and check channel routing and sync against the video. Repeat at the receiver when validating delivery.
