# Pulsar — Protocol

Pulsar extends the obs-websocket v5 baseline with
`pulsar` (outputs, capabilities, diagnostics and audio/video settings),
`pulsar-scene` (legacy scene/capture helpers) and `pulsar-scene-switch`
(transactional hot-lane Prepare/Take/Abort). Existing v5 tooling can use
supported baseline requests after authentication; desktop-UI operations
are not implied by the absence of a GUI.

Optional modules also register their own vendors, including
[`pulsar-capture-effects`](../plugins/pulsar-capture-effects/README.md).
Discover loaded capabilities before invoking a module.

The reference [TypeScript client](../packages/pulsar-client/README.md)
provides typed baseline/`pulsar` wrappers. Its `callVendor()` uses the fixed
`pulsar` name; other vendors use a raw `CallVendorRequest`.

For process boot, private runtime directories and wrapper lifecycle, see
[architecture](ARCHITECTURE.md) and [embedding](PRISM-EMBEDDING.md).

## Scene-switch runtime vendor (v1)

The production transport for [`pulsar.scene-switch.v1`](../scripts/contracts/scene_switch_v1/README.md)
uses the fixed obs-websocket vendor name `pulsar-scene-switch`. It is reached
only through the standard `CallVendorRequest` request; `Prepare`, `Take`, and
`Abort` are deliberately **not** top-level obs-websocket requests.

Send the complete v1 command envelope as `requestData` to the matching vendor
request type `Prepare`, `Take`, or `Abort`. `Dispatch` is retained only as a
compatibility alias when the envelope's `command_type` is present. The response is the correlated v1 event envelope. The same event
is emitted to subscribed clients as an obs-websocket `VendorEvent`, with the
v1 event in `eventData` and its `eventType` set to the v1 event type. `GetState`
returns the current runtime ID, state, revisions, role map, and server sequence.
It also exposes `operational` and `frozen`; after the frame-boundary rollback
freeze these are `false` and `true` respectively while the committed Program
route remains live.
It also reports `idempotency_cache_entries` and
`idempotency_cache_capacity` so an operator can observe the active retention
window. The process/session retains at most 4096 current-runtime command
outcomes: known command IDs replay exactly and are never evicted; once full,
new commands fail closed before mutation until the runtime is restarted.

The adapter validates every field strictly, hashes normalized compact sorted-key
JSON with SHA-256 for `(runtime_instance_id, command_id)` idempotence, and
replays the original response exactly. A different payload for an already-used
command ID is rejected without mutation. It bridges Prepare to the hot Preview
lane, waits for a real Preview-mix render before `PreviewReady`, and uses the
existing libobs atomic frame-boundary swap for Take. Abort and timeout cancel
only a still-pending swap; a callback already at the frame boundary wins and
is reported as `TakeCommitted` with the real frame ID and PTS.

### Optional dual-lane transitions (v1 core unchanged)

The scene-switch command envelope remains `pulsar.scene-switch.v1`; transition
composition is a process boot capability, not a new wire command. Set
`PULSAR_DUAL_LANE_TRANSITIONS=1` to enable the selected OBS `Fade` or
`Stinger` source for dual-lane Takes. The unset/default mode is the validated
atomic Cut. A transition is installed on the stable `ProgramView` at one frame
boundary and the final role exchange is committed at a later frame boundary;
the active encoder `video_t`, audio route, outputs and `PreviewView` identity
are not rebound. If the source is unavailable, duration is outside 50..20000 ms,
the transition start/queue fails, or an operator interrupts it, Pulsar records a
stable fallback reason and returns to Cut at a frame boundary while preserving
the current Program/Preview role map. Logs expose `transition_started`,
`transition_final_queued`, `transition_committed` (requested/actual duration,
frame IDs and PTS) and `transition_aborted`. Commit logs also carry bounded
runtime aggregates (`aggregate_count`, duration/frame `p50`, `p95`, `p99`) for
each transition kind. A Stinger asset is admitted only when its local file is
readable and has a recognized container header; missing, unreadable, or
invalid assets are rejected before the transition source is used or started
and record `fallback_to_cut=1` (the descriptor may remain listed so the Take
can fail closed to Cut). A duration below 50 ms (for example 49 ms) is rejected
by the scene-switch API with no mutation (request status 402); the internal
controller independently remains fail-closed and records `duration_invalid` if
called directly. Abort logs include observed `role_map_preserved`,
`surfaces_stable`, `video_t_stable`, and `invariant_valid` postconditions.

The reproducible raw-boundary runbook is
`python scripts/probe-transition-raw-boundary.py --exe <pulsar.exe> --transition both --phase both`
(the older `probe-transition-boundary.py` entry point remains equivalent).
It records a Queued abort and a `FinalQueued` abort, then performs a control
commit. The retained recording is decoded to raw RGB after a post-commit dwell.
The probe correlates the transition callback's `start_pts_ns`/`end_pts_ns` span
with an observed encoded-video PTS span; callback `frame_id` values are never
treated as encoded-frame indexes. The FinalQueued oracle counts the observed
`TakeAborted`/`TakeCommitted` route-map terminal events and checks their revision
deltas; exactly one terminal winner is required. A queued Abort may either win
and preserve the role map, or lose to an already committed Take and observe the
single committed role-map revision; in the latter case the Abort response is
the typed `CommandRejected`/`TAKE_NOT_PENDING` admission-race result and the
separate commit event is authoritative. Neither result is converted into a
second synthetic command. The raw recording supplies the settled red-to-green
boundary.
Two visual red/fade/green sequences are therefore valid when the first is an
interrupted composition and the route-map events show only one winning commit.
For Stinger, a coherent red-or-green base with a distributed WebM palette is
valid; only simultaneous red+green base-lane samples in one frame/tiles, black,
stale post-settlement frames, or a second route-map/revision commit fail the
probe. This pixel/event evidence is independent of structured post-abort
booleans. The graphics callback only logs observed frame/PTS and queues state
cleanup; recording decode and all filesystem I/O happen after output stop,
outside the callback.

## Connection

| | |
|---|---|
| Transport | WebSocket over TCP, **loopback (`127.0.0.1`) only** — the server binds that address and nothing else, so it is unreachable from the LAN. Widened only by an explicit `PULSAR_WS_BIND` (see the env table). |
| Port | `PULSAR_PORT` env var at spawn (default `4455`). The chosen port is echoed in the `PULSAR_READY` stdout sentinel. |
| Password | `PULSAR_PASSWORD` env var at spawn. Unset = Pulsar generates a fresh 22-char URL-safe random string and exposes it in the same sentinel. The seeded values are written to `<cwd>/obs-websocket/config.json` before `obs_module_load`, so a stale on-disk password from a prior session is never trusted. |
| Auth | Standard obs-websocket v5 challenge/response (sha256 of password + salt + challenge). A plain v5 client implementation handles the handshake unchanged. |
| Identify | `rpcVersion: 1`. `eventSubscriptions` defaults to `0x7FF` (all baseline categories). |

**Third-party clients: use `127.0.0.1`, not `localhost`.** The bind is a
single address at a time (`Config::BindAddress`, one value — never both
stacks at once), and that address is IPv4 loopback only, never `::1`. On
Windows, a client that resolves `localhost` may get the `::1` (IPv6)
candidate first and fail to connect, since nothing is listening there.
Prism is unaffected — it always targets `127.0.0.1` explicitly (see the
`PULSAR_READY` sentinel below) — but a third-party integration (Stream
Deck, Companion, Streamer.bot) configured with the hostname `localhost`
should be pointed at `127.0.0.1` explicitly instead. `PULSAR_WS_BIND`
(env table below) overrides the bound address if a different reach is
ever needed.

The READY sentinel format is stable and machine-parseable:

```
PULSAR_READY ws=ws://127.0.0.1:4455 password=8JvK56CjHa0-LYqS3dNC9n
```

A consumer reads stdout line-by-line until `^PULSAR_READY ` matches,
extracts `url` and `password` from the named groups, and opens the
WebSocket. Any line printed before the sentinel is libobs / plugin boot
log and may be forwarded to the consumer's log aggregator — but MUST
NOT block the boot. The sentinel always arrives last (or not at all,
in which case spawn timed out and the consumer should kill the child).

## Baseline — obs-websocket v5

Pulsar advertises **137 v5 request types** in its `GetVersion`
response. The full v5 reference is the source of truth:

➡️ <https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md>

The notable v5 surfaces Pulsar exercises:

| Category | Examples |
|---|---|
| General | `GetVersion`, `GetStats`, `BroadcastCustomEvent` |
| Scenes | `GetSceneList`, `GetCurrentProgramScene`, `SetCurrentProgramScene`, `CreateScene`, `RemoveScene` |
| Inputs | `GetInputList`, `CreateInput`, `RemoveInput`, `SetInputSettings`, `GetInputSettings`, `GetInputKindList` |
| Scene items | `CreateSceneItem`, `RemoveSceneItem`, `SetSceneItemTransform`, `GetSceneItemList` |
| Stream | `StartStream`, `StopStream`, `GetStreamStatus`, `SetStreamServiceSettings` |
| Record | `StartRecord`, `StopRecord`, `PauseRecord`, `ResumeRecord`, `GetRecordStatus`, `SplitRecordFile`, `CreateRecordChapter` (see *Recording — manual split and chapter markers*) |
| Audio | `GetInputVolume`, `SetInputVolume`, `GetInputMute`, `SetInputMute`, `GetInputAudioSyncOffset` |
| Filters | `GetSourceFilterList`, `CreateSourceFilter`, `RemoveSourceFilter`, `SetSourceFilterSettings` |
| Outputs | `GetOutputList`, `GetOutputStatus`, `StartOutput`, `StopOutput`, `ToggleOutput` (by-name; multi-destination control goes through `pulsar:*`) |
| Vendor | `CallVendorRequest` (the transport for `pulsar:*`, see below) |

Three things to keep in mind when driving the baseline against Pulsar:

1. **A start/stop request never reports an effect it did not observe.**
   `StartStream`/`StopStream`, `StartRecord`/`StopRecord`,
   `StartReplayBuffer`/`StopReplayBuffer`/`SaveReplayBuffer` and
   `StartVirtualCam`/`StopVirtualCam` — **and the by-name generic trio
   `StartOutput`/`StopOutput`/`ToggleOutput`** — re-read the real output
   state after the action and answer:
   - **success** when the output reached the requested state, or, for the
     asynchronous start/stop requests that do not return a completed file,
     when libobs accepted the action and is completing it (an rtmp connect
     thread, an `ffmpeg_muxer` flush);
   - **error** — `OutputNotRunning` (501) for a start, `OutputRunning`
     (500) for a refused stop, or `RequestProcessingFailed` (702) for an
     accepted `StopRecord` that remains active after its bounded 2 s flush
     window. `StopRecord` includes `outputPath`, so it returns success only
     after the output is inactive and never returns a stale path on the
     pending branch. On a 702 response, the client must consume the later
     `RecordStateChanged=STOPPED` event and re-read `GetRecordStatus` before
     reusing the process; that event carries the final output path. The
     `comment` carries the observed cause or state.

   Generic actions use the short verification window. The 2 s monotonic
   flush deadline leaves 500 ms of the 2.5 s request budget for scheduling
   and transport. A pending stop never triggers a second stop request. The
   request signatures and status enum are unchanged. `GetRecordStatus` also
   exposes the additive `outputTotalFrames` readiness counter.

   This replaces the pre-`#120` behaviour where an unconfigured output was
   reported as started (`result: true` followed by
   `GetXStatus.outputActive: false`).

   On the generic trio the refusal `comment` also **names the output**:
   ``The output `PulsarStream` did not start: no streaming service is
   configured …``. `ToggleOutput`'s `outputActive` response field is the
   state **read back** from libobs after the action, not `!wasActive` — on
   an accepted-but-still-connecting start it is `false`, matching the
   `GetOutputStatus` the client issues next.

   `GetOutputStatus.outputReconnecting` is a straight read of libobs'
   reconnect atomic (`obs_output_reconnecting`); no mirror of it exists
   anywhere in the plugin. Note the libobs semantics it comes with:
   `obs_output_active` is `active || reconnecting`, so a reconnecting
   output reports **both** `outputActive: true` and
   `outputReconnecting: true`. Read the pair — `outputActive` alone does
   not mean bytes are leaving.
   **Pause is guarded the same way** (`#130`). `PauseRecord` and the pause
   branch of `ToggleRecordPause` refuse rather than report a pause they did
   not take:
   - `OutputNotRunning` (501) when no recording is running at all —
     `obs_output_pause()` returns false on an inactive output and the
     frontend entry point is `void`, so this used to answer success;
   - `InvalidResourceState` (604) when `GetRecordStatus.outputTotalFrames` is
     still `0`. Pausing before the muxer received its first video frame wedges
     libobs' pause timeline permanently (upstream defect: the pause
     window is computed from an encoder timestamp that is still zero, so
     the pause never lifts and the replay buffer sharing those encoders
     stops producing files). Audio can make `outputBytes` non-zero before
     this point, so bytes are not a sufficient readiness test. The `comment`
     names the cause; the client lifts the condition itself by polling
     `outputTotalFrames`, which is part of `GetRecordStatus`.
2. **`StartStream` ≠ go live.** The v5 `StartStream` request talks to
   the singleton `PulsarStream` rtmp_output created by
   `pulsar-frontend-stub`. Since `#131` the frontend **binds the
   configured service to that output** (`obs_output_set_service`) before
   starting it, so the v5 single-stream path is genuinely usable by
   standard v5 clients (Stream Deck, Companion, Streamer.bot, Aitum) —
   configure a service with `SetStreamServiceSettings`, then
   `StartStream`. It succeeds as soon as libobs accepts the start; the
   TCP connect completes afterwards, so a success here means "accepted",
   not "on air" — poll `GetStreamStatus` for that, and expect
   `outputActive: false` for as long as the connect is in flight.
   When the bound service cannot be connected to at all (no service, or
   an `rtmp_common`/`rtmp_custom` whose server or key is missing) the
   request **fails** with `OutputNotRunning` and a `comment` naming the
   service as the cause.

   **The `rtmp_common` service type is not available on this path.**
   `SetStreamServiceSettings` with `streamServiceType: "rtmp_common"` is
   refused (`InvalidRequestField`, 400) whatever platform the settings
   name — Twitch, YouTube, Kick, Trovo, or none at all — and so is a
   `StartStream` that would reach such a service. An `rtmp_common`
   service resolves its ingest from a service list downloaded at runtime,
   which Pulsar does not control, which carries **cleartext** `rtmp://`
   entries, and which falls back to the cleartext
   `rtmp://live.twitch.tv/app` for Twitch when the list is absent (first
   run, cold cache, offline) — the stream key would go on the wire
   unencrypted. Push an `rtmp_custom` service with an explicit server
   instead; for Twitch, send with `pulsar:StartDestination`, whose ingest
   is an `rtmps://` constant pinned at compile time (`static_assert`,
   `pulsar-multi-stream`).

   The **boot placeholder is neutral**: before any configuration the
   stream service is an empty `rtmp_custom` naming no platform, so
   `GetStreamServiceSettings` reports `rtmp_custom` with no server and no
   key, and `StartStream` fails with `OutputNotRunning` for want of a
   destination — not because a platform was rebutted.

   **The destination is validated up front**, with the same rules
   `pulsar:StartDestination` applies: the resolved server must be an
   `rtmp://` or `rtmps://` URL and the stream key must be non-empty, or
   `SetStreamServiceSettings` answers `InvalidRequestField` (400) with
   the cause named and **applies nothing**. Same-type calls still merge
   onto the current settings (unchanged), and it is the merged result
   that is validated — a partial update cannot inherit its way past the
   rules.
   `StreamStateChanged` with `outputState: OBS_WEBSOCKET_OUTPUT_STARTING`
   is emitted **only after** `obs_output_start()` really took the action
   (it used to be emitted unconditionally, ahead of the start, so a
   refused start still put a `STARTING` on the wire). The event is
   therefore a reliable signal that libobs accepted the start; the
   `STOPPED` that follows a failed connect is the normal sequel.
   `pulsar:StartDestination` (multi-stream) remains the recommended path
   for Prism and for anything sending to more than one destination.
3. **`StartRecord` writes to `<cwd>/recordings/`** by default. Override
   with `PULSAR_RECORD_DIR` at spawn. Filenames are
   `pulsar-<YYYYMMDD-HHMMSS>.mp4`.
4. **`RemoveInput` really removes** (`#129`). The v5 contract promises the
   input's scene items go with it; libobs delegates that prune to the
   frontend, and Pulsar's frontend stub did not implement it, so the input
   and its items stayed listed forever unless the scene holding them was
   itself removed. The stub now handles libobs' `source_remove` signal and
   prunes every scene, so `GetInputList` and `GetSceneItemList` both stop
   listing the source — including in scenes that are not the program scene
   (which is precisely where the defect used to hide).
5. **`SetInputAudioTracks` is judged by the output** (`#157`). Enabling a
   track that no encoder of the streaming output consumes now **fails**
   with `InvalidResourceState` (604) and **applies nothing**; the
   `comment` names the tracks requested and the tracks actually bound,
   both read off libobs (`… Requested: 4. Bound to the output: 1 (read
   from the streaming output's encoder slots). Nothing was changed.`).
   It used to answer success.

   Do not verify this one against the input. `GetInputAudioTracks` reads
   the mixer bits of the source, which libobs writes whatever any output
   carries — and it defaults every fresh source to *all six tracks
   enabled*. So the input reports `true` for tracks that reach no
   encoder; the oracle is `capabilities.audio_tracks.bound`, the same
   walk of the output's encoder slots the request performs.

   Only **enabling** is judged: `{"4": false}` succeeds — turning audio
   off is honest whatever the output carries. And when no streaming
   output exists at all nothing is refused, because nothing was read.

   Since `1.6.0` the output CAN carry several tracks (`#168`, see
   *Multi-track audio* below), so this refusal is no longer a statement
   about Pulsar's ceiling — it is a statement about **this spawn's**
   routing. A default spawn still binds one encoder on track 1
   (`audio_tracks.bound: 1`, `tracks: [1]`) and refuses tracks 2..6
   exactly as before.

   One consequence for anyone reading the output's slots directly: **the
   slot index is not the track number.** OBS packs the selected tracks
   into consecutive slots, so an output carrying tracks 1 and 3 binds
   them at slots 0 and 1. The track is the encoder's own mixer index;
   inferring it from the slot would refuse track 3 and accept track 2 on
   exactly that output — #157's mistake, one level down.

## `pulsar:*` vendor namespace

All vendor traffic goes through the v5 `CallVendorRequest` request.
The wire shape is:

```jsonc
{
  "op": 6,                            // Request opcode
  "d": {
    "requestType": "CallVendorRequest",
    "requestId": "<client-correlation-id>",
    "requestData": {
      "vendorName": "pulsar",
      "requestType": "GetDestinations",  // or any of the requests below
      "requestData": { /* request-specific fields */ }
    }
  }
}
```

The response wraps the same way: the v5 envelope's `responseData` field
holds the vendor's `responseData`. On error, the inner `responseData`
includes a string `error` field; everything else returns the
request-specific shape.

The reference client wraps this for you — `pulsar.callVendor("X", { ... })`
deals with the envelope.

### Field naming

The vendor handlers are written in C++ against `obs_data_t`, which uses
**snake_case**. The TypeScript client in this repo translates to/from
camelCase at its boundary (`packages/pulsar-client/src/wire.ts`); raw
clients see snake_case on the wire.

### Deterministic scene switching (`pulsar.scene-switch.v1`)

The scene-switch contract is a versioned, transport-neutral command/event
envelope. Its canonical schema, reference state machine, fixtures, and
contract tests live in
[`scripts/contracts/scene_switch_v1/`](../scripts/contracts/scene_switch_v1/). A future
vendor adapter may carry these objects through `CallVendorRequest`, but it
must preserve the fields and ordering rules; the contract does not replace or
alter any obs-websocket v5 request.

The normative lifecycle is:

```text
Prepare → PrepareAccepted → PreviewReady(first_frame_id, first_pts_ns)
       → Take → TakeAccepted → TakeCommitted(frame_id, pts_ns)
                                  └─ or TakeAborted(reason)
```

Every command is correlated by `command_id`, `intent_id`, and
`runtime_instance_id`, guarded by `expected_revisions` (`program`, `preview`,
`role_map`) and optionally `expected_server_seq`. Every event carries the
before/after revisions, role map, monotone `server_seq`, monotone observation
timestamp, and canonical payload digest. `TakeAccepted` freezes the future
Preview until commit or abort; a retry with the same command ID and canonical
payload replays the original event without a second commit. A changed payload
or stale revision is rejected with a stable error code and no route/surface
mutation. `TakeCommitted` is the sole event that carries the frame-boundary
frame ID/PTS evidence required to correlate the actual on-air cut.

### Requests

| Request | Purpose | Request fields | Response fields |
|---|---|---|---|
| `GetDestinations` | List every registered destination. | — | `destinations: Destination[]`, `error?` |
| `CreateDestination` | Register a new destination. Server validates kind + URL/key combination. | `kind`, `name?`, `url?`, `key?` | `id`, `error?` |
| `RemoveDestination` | Remove a destination. Gracefully stops it first if active. | `id` | `removed: bool`, `error?` |
| `StartDestination` | Lazily create the underlying `obs_output_t`, attach shared encoders, call `obs_output_start`. | `id` | `started: bool`, `error?` |
| `StopDestination` | `obs_output_stop` + async muxer trailer write. | `id` | `stopped: bool`, `error?` |
| `StartAllDestinations` | Start every registered destination concurrently. Failed starts are logged server-side; the call resolves once the registry has tried them all. | — | `ok: bool`, `error?` |
| `StopAllDestinations` | Mirror of the above. | — | `ok: bool`, `error?` |
| `GetVideoSettings` | Snapshot the encoder + reset_video state. Includes the boot-fixed encoder identity (`video_encoder` / `video_preset` / `video_profile`). | — | `fps`, `width`, `height`, `video_bitrate`, `video_rate_control`, `video_keyint_sec`, `audio_bitrate`, `video_encoder`, `video_preset`, `video_profile`, `error?` |
| `SetVideoSettings` | Mutate encoder bitrates **live**. Setting `fps` / `width` / `height` is rejected — those require boot-time env vars (`PULSAR_FPS`, `PULSAR_RESOLUTION`). `video_encoder` / `video_preset` / `video_profile` are likewise rejected: encoder identity is boot-fixed via `PULSAR_VIDEO_ENCODER` (no live swap — see ADR 004 §3.4). Audio bitrate is only applied while the audio encoders are idle, and is applied to **every** audio encoder the streaming output carries (`audio_tracks_updated` says how many) — patching slot 0 alone would report a whole write and perform a partial one. | `video_bitrate?`, `audio_bitrate?` | `changed: bool`, `video_bitrate?`, `audio_bitrate?`, `audio_tracks_updated?`, `error?` |
| `GetCapabilities` | **Capability manifest** — the authoritative statement of what this Pulsar can do (Prism ADR 027 §3.1/§3.2). Enumerates the encoder families this build exposes (via `obs_enum_encoder_types()`, mapped to Pulsar short names) plus the bitrate windows, each with its application regime. Declares, per enumerated family, its presets / profiles / rate-controls / keyint and bitrate windows (`capabilities.encoder_families`, all `boot-fixed`), the audio block (monitoring, tracks, sample rate, speaker layout), the presence-only inventories (registered filters, source kinds, destination kinds), the effective video colorimetry, and the graphics adapters + admitted output scales (`capabilities.graphics_adapters` / `output_scales`, ADR 027 Amendment 1). Off-air detection; `active_encoder` is the family bound to the streaming output. See the manifest, encoder-block and list-encoding notes below. | — | `version: number`, `capabilities: { [name]: CapabilityEntry }`, `encoders: {value: string}[]`, `active_encoder: string`, `video_bitrate?: {min, max}`, `audio_bitrate?: {value: number}[]`, `error?` |
| `GetAudioTracks` | What each output actually carries: per output (`stream` / `record` / `replay`), the encoder bound at each slot, the **track** it pulls from (`obs_encoder_get_mixer_index() + 1`, *not* the slot index), its name, codec, bitrate, `active` flag and `encoded_frames`. An output that does not exist is **absent** from the list, never an empty entry. | — | `count: number`, `outputs: { output, slots: { slot, track, encoder, codec?, bitrate, active, encoded_frames }[] }[]`, `error?` |
| `MeasureAudioTrackFlow` | Measure, for a bounded window, the audio that actually **flows** on each of the six libobs mixes — i.e. what each track's encoder is fed. Installs a raw audio callback on every mix for `duration_ms`, then removes it (a permanently connected callback would force libobs to mix all six buses for the process's lifetime). `encoder_bound` says whether the streaming output carries an encoder for that track, and is **omitted** off-air rather than guessed. This is the only read that distinguishes *routed* from *consumed*: see the note below. | `duration_ms?` (50..2000, default 300) | `duration_ms`, `tracks: { track, frames, peak, encoder_bound? }[]`, `error?` |
| `GetProgramAudioRoute` | Read the explicit common r2 Program audio route. The route identity is captured from the process-wide libobs `audio_t`, and every present frontend-owned output (`stream`, `record`, `replay`, `program-return`, `preview-return`) reports whether it carries that same identity. `tracks` are the actual encoder-fed mixer indexes with persistent raw-audio counters and a bounded recent PTS series. A video Cut never changes this route. | — | `schema_version`, `route_id: "program-common"`, `route_name: "ProgramAudio"`, `scope: "program"`, `cut_audio_policy: "common-program-route-unchanged"`, `audio_identity`, `stable`, `outputs`, `sources`, `tracks`, `pts_monotone`, `pts_samples`, `preview_audio_supported: false`, `afv_supported: false`, `observed`, `route_error?`, `error?` |
| `GetAdaptiveState` | Snapshot the bitrate adaptation worker. | — | `enabled`, `target_kbps`, `current_kbps`, `floor_kbps`, `stable_ticks`, `adjustments_total`, `last_delta_total`, `last_delta_dropped`, `last_drop_ratio`, `error?` |
| `GetMonitoringDeviceList` | Playback devices audio monitoring can be routed to, enumerated from the machine **at call time** (`obs_enum_audio_monitoring_devices`), plus libobs's own dynamic `default` id at the head of the list — it is the device `pulsar-headless` binds at boot and a real choice, not a placeholder. `devices` is empty when the build has no monitoring backend. | — | `available: bool`, `devices: { id, name }[]`, `active_device_id?`, `active_device_name?`, `error?` |
| `SetMonitoringDevice` | Route monitoring to `device_id`. An id the machine does not enumerate is **refused by name**: `obs_set_audio_monitoring_device()` stores any non-empty pair and returns `true`, so an unchecked id would be accepted into silence. The write is reported only after `obs_get_audio_monitoring_device()` reports it in force (read-back); the returned `device_id` is that read-back, not the request. Proves the bind, not that the endpoint is audible. | `device_id` | `changed: bool`, `device_id`, `device_name`, `error?` |
| `SetAdaptiveEnabled` | Toggle the worker. Disabling pauses sampling; the encoder bitrate is left at whatever value the worker last applied. Re-enabling resets `stable_ticks` to 0 so the loop re-warms before any climb attempt. | `enabled` | `enabled: bool`, `error?` |
| `GetDiagnostics` | ADR 005 §3.6.1 diagnostic extraction. Always returns per-level counters since start (`count_error`/`count_warn`/`count_info`/`count_debug`) and the known output/destination state — none of that carries message content. `log_path` and `recent_warn_error_lines` (served from memory, never a file re-read) are refused with an explicit `error` — never a silent empty array — unless obs-websocket is bound to the loopback interface; a bind widened via `PULSAR_WS_BIND` gets the same refusal. `max_lines` is clamped server-side regardless of what is asked. | `max_lines?` (server-capped) | `count_error`, `count_warn`, `count_info`, `count_debug`, `outputs: { output, active }[]`, `destinations: { id, name, kind, enabled, active }[]`, `log_path?`, `recent_warn_error_lines?: { line }[]`, `error?` |
| `StopLogFileWrite` | ADR 005 §3.6.2 kill switch. Stops file writes on the running log sink **without a restart**; deliberately asymmetric — it never reopens the file, a restart is the only way to resume. No path in or out of scope: it acts on the one sink this process owns. The stop itself is journalled as the last line of the file before it closes. A second call is a no-op reporting `already_stopped: true`, never an error. | — | `stopped: bool`, `already_stopped: bool`, `log_path?`, `error?` |

### Common Program audio route (r2, issue #245)

`GetProgramAudioRoute` is the wire-level contract for the initial dual-lane
audio scope. `route_id=program-common` and `route_name=ProgramAudio` identify
one process-wide libobs `audio_t`; the frontend captures it once at setup and
reuses it for every frontend-owned audio encoder. The
`outputs[].audio_matches_route` flags and `audio_identity` values are the
read-back evidence that an audio-capable output consumes that same bus.
`program-return` and `preview-return` are video-only surfaces and therefore
carry `audio_supported=false` explicitly; they are not inferred to have a
second audio route. `sources` records only present audio-capable sources bound
to the main canvas source channels `1..MAX_CHANNELS-1` (currently `1..63`).
Channel 0 is deliberately excluded: it is the mutable dual-lane video root
that changes between `PulsarLaneA` and `PulsarLaneB` on a Cut and is not part of
the Program audio identity. Each source entry's `channel`, `identity`, `id`,
and `name` describes the actual audio source set. `tracks[].mixer_index`
identifies the actual encoder-fed mix (track number is `mixer_index + 1`, never
an output slot).

Each observed track reports `blocks`, `frames`, `first_pts_ns`,
`last_pts_ns`, `pts_samples`, `pts_regressions`, `pts_monotone`, and a bounded
`pts.series_ns` / `pts_series_ns` history. The callback is attached only to
mixers consumed by a frontend-owned encoder, so `observed=true` is evidence of
real audio flowing to an encoder rather than a configuration read-back. A
missing encoder is represented by `observed=false` and `route_error`; it is
never replaced with a fabricated track.

The r2 Cut policy is explicit: video Cut swaps the Program/Preview video roots
at a frame boundary while the common Program audio route remains unchanged.
Preview audio and AFV (audio-follow-video) are unsupported in r2. They MUST
NOT be inferred from the video lane, the selected Preview scene, or an output
slot; an independent Preview mix requires a separately specified contract and
validation issue.

Representative response shape (raw vendor wire uses `snake_case`):

```jsonc
{
  "schema_version": 1,
  "route_id": "program-common",
  "route_name": "ProgramAudio",
  "scope": "program",
  "cut_audio_policy": "common-program-route-unchanged",
  "audio_identity": "0x...",
  "stable": true,
  "preview_audio_supported": false,
  "afv_supported": false,
  "observed": true,
  "outputs": [{
    "output": "record",
    "audio_supported": true,
    "audio_identity": "0x...",
    "audio_matches_route": true,
    "slots": [{ "slot": 0, "track": 1, "encoder": "PulsarAudioEnc" }]
  }],
  "tracks": [{
    "track": 1,
    "mixer_index": 0,
    "pts_monotone": true,
    "pts": {
      "first_ns": 1000000000,
      "last_ns": 1080000000,
      "samples": 5,
      "regressions": 0,
      "monotone": true,
      "series_ns": [{ "pts_ns": 1000000000 }, { "pts_ns": 1020000000 }]
    }
  }]
}
```

#### The capability manifest (`GetCapabilities`)

`GetCapabilities` is the **single authoritative statement** of what the running
Pulsar can do. Two structural rules hold for every entry — including the
encoder / audio / inventory / video blocks that land later:

1. **Values are read, never decreed.** Every number comes from libobs (encoder
   properties). A value Pulsar cannot read is **declared absent** — the key is
   simply omitted — and is *never* replaced by a plausible constant. Absence is
   a positive answer: the consumer keeps its own static bound.
2. **Every entry declares its application regime** next to its values, so the
   consumer derives its apply-class instead of decreeing one.

| Regime | Meaning |
|---|---|
| `live` | settable on a running Pulsar |
| `boot-fixed` | fixed at boot (env vars), refused hot |
| `read-only` | observable, never settable |

```jsonc
{
  "version": 1,
  // Pre-manifest top-level keys, kept verbatim for backward compatibility.
  "encoders": [{ "value": "x264" }],
  "active_encoder": "x264",
  "video_bitrate": { "min": 200, "max": 50000 },
  "audio_bitrate": [{ "value": 64 }, { "value": 96 }],
  // Regime-carrying entries, keyed by capability name.
  "capabilities": {
    "encoders":       { "applicability": "boot-fixed", "values": [{ "value": "x264" }] },
    "active_encoder": { "applicability": "boot-fixed", "value": "x264" },
    "video_bitrate":  { "applicability": "live", "min": 200, "max": 50000, "step": 50 },
    "audio_bitrate":  { "applicability": "live", "min": 64, "max": 512, "step": 32,
                        "values": [{ "value": 64 }] },
    // Per-family encoder detail (ADR 027 §3.3 bloc 1) — see below.
    "encoder_families": { "applicability": "boot-fixed", "values": [ /* … */ ] },
    // Inventories -- presence only, no bound, ever (see below).
    "filters":           { "applicability": "live",
                           "values": [{ "value": "color_filter_v2" }] },
    "source_kinds":      { "applicability": "live",
                           "values": [{ "value": "window_capture" }] },
    "destination_kinds": { "applicability": "live",
                           "values": [{ "value": "rtmp_custom" }, { "value": "twitch" }] },
    // Why the NVIDIA filters are (or are not) in `filters` above -- see below.
    "nv_filters":        { "applicability": "read-only", "module_loaded": false,
                           "afx": { "usable": false }, "vfx": { "usable": false } },
    // Effective video colorimetry -- observable, never settable.
    "video_colorimetry": { "applicability": "read-only", "value": "709",
                           "range": "Partial", "format": "NV12" },
    // Audio block (ADR 027 §3.3 bloc 2).
    "audio_monitoring":    { "applicability": "live", "available": true,
                             "device_bound": true, "device_id": "default",
                             "device_name": "Default", "device_selectable": true },
    "audio_tracks":        { "applicability": "read-only", "count": 6, "bound": 1,
                             "tracks": [{ "value": 1 }] },
    "audio_sample_rate":   { "applicability": "read-only", "hz": 48000 },
    "audio_speaker_layout":{ "applicability": "read-only", "layout": "stereo",
                             "channels": 2 },
    // Adapters and scales (ADR 027 Amendment 1) -- see below.
    "graphics_adapters": { "applicability": "read-only", "active_index": 0,
                           "values": [{ "value": "NVIDIA GeForce RTX 4070", "index": 0 }] },
    "output_scales":     { "applicability": "boot-fixed",
                           "canvas": { "width": 1920, "height": 1080 },
                           "values": [{ "value": "1920x1080", "width": 1920,
                                        "height": 1080, "scale": 1.0 }] },
    // Recording container + marker support (issue #166, ADR Prism 028 §3.5 B5/B6).
    "record_container": { "applicability": "boot-fixed", "value": "mp4",
                          "values": [{ "value": "mp4" }, { "value": "mkv" }] },
    "record_markers":   { "applicability": "read-only",
                          "split_file": true, "add_chapter": false }
  }
}
```

Compatibility contract, in both directions:

- **`version`** is bumped only on a *structural* change. Adding an entry under
  `capabilities` is additive and does **not** bump it.
- A client that does not know `capabilities` ignores it and keeps reading the
  top-level keys. A client that does must tolerate entries — and regime strings
  — it has never heard of.
- A **missing block** leaves the consumer's static bound intact; it is not an
  error and must not be read as `read-only`.
- The published bitrate windows are the **intersection** of what the encoder
  advertises and what Pulsar's own setter accepts (`SetVideoSettings`:
  `200..50000` kbps video, `32..512` kbps audio). The manifest therefore can
  never announce a value the setter would reject — it may only narrow.

##### Encoder entries (ADR 027 §3.3 bloc 1) — `capabilities.encoder_families`

What each encoder family this build enumerates actually offers. The **whole
block is `boot-fixed`**: preset, profile, rate-control and keyint are chosen by
`PULSAR_VIDEO_*` at spawn and `SetVideoSettings` refuses them hot. That is the
fact, not a limitation waiting to be lifted (ADR 027 §3.5).

```jsonc
"encoder_families": {
  "applicability": "boot-fixed",
  "values": [
    {
      "value": "x264",                                  // whitelisted family short name
      "presets":       [{ "value": "veryfast" }],       // the family's preset knob
      "profiles":      [{ "value": "high" }],           // H.264 profiles
      "rate_controls": [{ "value": "CBR" }],
      "keyint_sec":    { "min": 0, "max": 20, "step": 1 },
      "bitrate":       { "min": 200, "max": 50000, "step": 50 }
    }
  ]
}
```

- **Every value is read from that family's libobs properties**, never listed in
  Pulsar's source: presets come from the family's own preset knob (`preset` for
  x264/AMF and the 31.0+ NVENC encoder, `preset2` on the pre-31.0 NVENC compat
  ids `jim_nvenc` / `ffmpeg_nvenc`, `target_usage` for QSV),
  profiles from `profile`, rate-controls from `rate_control`, and the two
  windows from the `keyint_sec` / `bitrate` int properties.
- **A family the binary does not register is absent from the list.** No entry is
  fabricated for an encoder this build was not compiled with, and a field the
  encoder does not advertise is omitted rather than defaulted.
- `profiles`, `rate_controls` and the two windows are **intersected** with what
  Pulsar's boot setter accepts (`PULSAR_VIDEO_PROFILE` ∈ {baseline, main,
  high}, `PULSAR_VIDEO_RATE_CONTROL` ∈ {CBR, VBR, CQP}, `PULSAR_VIDEO_KEYINT_SEC`
  0..20) — the manifest may only narrow. `presets` are **not** narrowed: the
  boot whitelist is a per-family table that the manifest deliberately does not
  mirror, so a preset listed here may still be normalised to the family default
  at spawn.
- The family bound to the streaming output is read from the **live encoder**;
  the others from their registered encoder id.

##### Audio entries (ADR 027 §3.3 bloc 2)

| Entry | Fields | Regime | Source |
|---|---|---|---|
| `audio_monitoring` | `available: bool`, `device_bound: bool`, `device_selectable: bool`, `device_id?`, `device_name?` | `live` | `obs_audio_monitoring_available()`, `obs_get_audio_monitoring_device()` |
| `audio_tracks` | `count: number`, `bound?: number`, `tracks?: {value: number}[]` | `read-only` | `MAX_AUDIO_MIXES`; `bound` counts the streaming output's occupied slots and `tracks` names them, each read from its encoder's mixer index (#168) |
| `audio_sample_rate` | `hz: number` | `read-only` | `obs_get_audio_info()` |
| `audio_speaker_layout` | `layout: string`, `channels: number` | `read-only` | `obs_get_audio_info()` + `get_audio_channels()` |

`layout` is one of `mono`, `stereo`, `2.1`, `4.0`, `4.1`, `5.1`, `7.1`. A libobs
`SPEAKERS_UNKNOWN` yields **no** `audio_speaker_layout` entry at all — an unknown
layout is declared absent, not published as the string `"unknown"`.

Two points carry the whole block:

- **`available` and `device_bound` are always emitted**, `true` or `false`. A
  Pulsar with no monitoring device answers an explicit, readable `false`; it does
  not stay silent. `device_id` / `device_name` appear **only** when
  `device_bound` is `true`. A consumer must not read a *missing*
  `audio_monitoring` entry (a pre-#143 Pulsar) as `device_bound: false` — an
  absence is not a "no".
- **Monitoring is `live`** since #173. `live` requires the write *and* the
  read-back to be genuinely supported hot, and both now exist:
  `pulsar-headless` binds `"Default"` / `"default"` at boot (v1.7.0), and
  `SetMonitoringDevice` changes the device afterwards, reporting success only
  after reading it back. `device_selectable` is what gates a consumer-side
  selector: it is `true` only where the requests can honour it (a build with no
  monitoring backend refuses both), and an **absent** `device_selectable` (a
  pre-#173 Pulsar) is not a `false` — it is a silence, and a consumer must not
  offer a selector on it.

`bound` is omitted off-air, when no streaming output exists to read tracks from.

##### Inventories — presence, never permission (ADR 027 §3.3 block 3)

`filters`, `source_kinds` and `destination_kinds` answer **what exists in this
binary**, and nothing else. All three are enumerated from the running process —
`obs_enum_filter_types()`, `obs_enum_input_types()`, and Pulsar's own
`DestinationKind` walked through `kind_to_string()` and gated on the obs output
type that serves it (`rtmp_output` / `ffmpeg_muxer`) being registered. There is
no hard-coded list behind any of them.

- **No filter property bound is ever emitted here.** Which filter settings may
  be written, and between which values, stays owned by the consumer's closed
  whitelist (Prism ADR 023 §3.3, under its own security clearance). Deriving a
  bound from this inventory would void that control — it is the one thing
  ADR 027 §3.1 forbids outright.
- **Destination kinds do not alter anyone's dispatch.** The list is informative;
  a `kind` the consumer does not know stays ignorable and is never routed.
- `source_kinds` enumerates **inputs**, not `obs_enum_source_types()` (which
  also yields filter and transition types — not things one creates as a source).
- The regime is `live`: a filter, a source or a destination of a declared kind
  can be created on a running Pulsar.
- An enumeration that yields nothing publishes **no entry at all**, so the
  consumer keeps its own static list instead of reading an empty array as
  "this binary registers none".

##### NVIDIA filters capability (`nv_filters`, issue #167)

The `filters` inventory above answers *is `nvidia_audiofx_filter` registered*.
When it is not, four different situations look identical from the outside —
this build has no `nv-filters`, no SDK is installed, the SDK is too old, the
TensorRT models are missing — and they call for four different answers from an
operator. `nv_filters` is what separates them.

It is also the manifest half of Prism **ADR 023 Amendment 3 §A3.4**: the
`nv-filters` module now **refuses to load at all** unless this same probe is
positive, so what is published here is the *load decision itself*, read from
the same code (`plugins/pulsar-nv-secure-load/`), not a reconstruction of it.

```jsonc
"nv_filters": {
  "applicability": "read-only",
  "module_loaded": false,          // a filter type of the module is registered
  "afx": { "directory_designated": false, "dlls_present": false,
           "models_present": false, "min_version": "1.6.1.2",
           "usable": false },      // "version" OMITTED when unreadable
  "vfx": { "directory_designated": true,  "dlls_present": true,
           "models_present": true, "version": "0.7.6.0",
           "min_version": "0.7.6.0", "usable": true }
}
```

- Regime **`read-only`**: nothing over the wire installs an SDK, moves the
  directory, or reopens the load decision — that was taken at boot.
- `version` is **omitted, never zeroed**, when the file's version resource
  cannot be read (§3.3 §1). An unreadable version is *absent*, and absence can
  never satisfy `min_version` — it is not "probably recent enough".
- `directory_designated` says a directory passed validation — which includes
  **not being writable by the account Pulsar runs as** (an operator-writable
  SDK directory is one an attacker under that account can stock). The **path
  itself is deliberately not published**: the consumer has no use for it, and
  a manifest is not a place to hand out filesystem layout.
- `usable` is the conjunction — directory, DLLs, models, version. `module_loaded`
  is read back from `obs_enum_filter_types()`, so the two disagreeing means the
  gate and the loader have drifted apart, which is worth seeing.
- No filter property bound is published here either: which nv-filter settings
  may be written stays the consumer's closed whitelist (Prism ADR 023 §3.3).

##### Video colorimetry (ADR 027 §3.3 block 4)

`video_colorimetry` reports the colourspace (`value`), range and pixel format
actually in force, read back from `obs_get_video_info()`. They are pinned once
at `obs_reset_video` (`plugins/pulsar-headless/main.cpp`) and the regime is
**`read-only`, not `boot-fixed`**: no request *and no env var* selects another
one, so promising a respawn knob would be a lie. For the same reason the entry
publishes **no list of "available" spaces** — nothing can select one, and
announcing a choice the binary cannot honour is exactly the decree §3.1 exists
to prevent. `range` and `format` carry libobs' own names (`Partial`/`Full`,
`NV12`, …), `value` the compact token `601` / `709` / `srgb` / `2100pq` /
`2100hlg`. A colourspace enum this build cannot name is declared absent.

##### Adapters and output scales (ADR 027 Amendment 1)

Two facts of the machine that a consumer used to decree: which graphics
adapters exist, and which output resolutions are admissible for the canvas this
Pulsar is running.

| Entry | Fields | Regime | Source |
|---|---|---|---|
| `graphics_adapters` | `values: {value: string, index: number}[]`, `active_index?` | `read-only` | `gs_enum_adapters()` inside `obs_enter_graphics()`; `active_index` from `obs_video_info.adapter` |
| `output_scales` | `canvas: {width, height}`, `values: {value: "<W>x<H>", width, height, scale?}[]` | `boot-fixed` | `obs_get_video_info()` — `base_*` for the canvas, `output_*` for the admitted resolution |

- **Adapters are enumerated by libobs**, never listed here: `gs_enum_adapters()`
  dispatches to the graphics subsystem's own enumeration (d3d11 on Windows).
  Each item carries the **index** `obs_video_info.adapter` is expressed in — a
  name without it could not be matched against `active_index`, which is the
  whole point of the entry (Prism pinned adapter `0` without ever asking).
  The regime is **`read-only`, not `boot-fixed`**, for the same reason as
  colorimetry: `pulsar-headless` pins `ovi.adapter` at `obs_reset_video` and
  exposes no env var, so `boot-fixed` would advertise a knob that does not
  exist. A walk that yields nothing publishes **no entry at all**.
- **Scales are derived from what this binary can establish**, not from a ladder
  of downscale factors. `reset_video()` sets base *and* output from the single
  `PULSAR_RESOLUTION` value, `SetVideoSettings` refuses `width`/`height` hot,
  and nothing calls `obs_encoder_set_scaled_size()` — so today the admitted set
  is exactly the one resolution libobs reports, and it will grow by itself the
  day a downscale path lands. Publishing a factor ladder would announce
  resolutions Pulsar cannot honour, which is what §3.1 forbids. The regime is
  `boot-fixed` because `PULSAR_RESOLUTION` genuinely selects it at spawn.
- `scale` is the ratio to the canvas, and is **omitted** when the two axes do
  not share one — a single ratio that holds on one axis only is not a scale.
  `value` is the `"<W>x<H>"` label; `width`/`height` are the load-bearing pair.
- **Restrictive, as everywhere else**: an adapter or a scale the consumer's own
  registry does not know stays non-selectable. The manifest may only narrow.

##### Recording container and markers (issue #166, ADR Prism 028 §3.5 B5/B6)

| Entry | Fields | Regime | Source |
|---|---|---|---|
| `record_container` | `value: "mp4"\|"mkv"`, `values: {value}[]` | `boot-fixed` | `PULSAR_RECORD_CONTAINER`, read back off the recording output's own `extension` setting |
| `record_markers` | `split_file: boolean`, `add_chapter: boolean` | `read-only` | derived from the recording output's registered id (`ffmpeg_muxer` registers `split_file` alone; `mp4_output`/Hybrid MP4, out of scope, additionally registers `add_chapter`) |

- **`record_container` is boot-fixed**: `PULSAR_RECORD_CONTAINER` selects `mp4`
  (default) or `mkv` once at `setup()`, and mutating it mid-archive would break
  the file currently being written. The value published here is read off the
  recording output's live settings, not re-parsed from the env var, so it
  reflects what the output will actually write.
- **`record_markers` is read-only**: `SplitRecordFile` / `CreateRecordChapter`
  delegate straight to the recording output's proc handler and neither request
  writes anything back, so there is no apply-class to advertise. Calling either
  proc merely to probe for its presence is not an option — on an active
  recording both genuinely perform the action (arm a real split / write a real
  chapter), so the read is a real read, not a decreed constant: it comes from
  the output's own registered id, the one input libobs uses to decide which
  procs a given output type carries.
- `CreateRecordChapter` refuses unconditionally today because the recording
  output is `ffmpeg_muxer`; making `add_chapter` true would require switching
  to `mp4_output` (Hybrid MP4), which drops `split_file` — an architecture
  decision out of scope for this entry (§5 of issue #166).

> **List encoding on the wire.** libobs vendor handlers can only serialise
> arrays as arrays of *objects* (`Utils::Json::ObsDataToJson` walks each
> `obs_data_array` item as an `obs_data`), never bare JSON scalar arrays. So
> `GetCapabilities` wraps each `encoders` / `audio_bitrate` /
> `encoder_families.*` element in a one-field `{ "value": … }` object (encoder
> family items carry their detail beside that `value`). `@clodocapeo/pulsar-client`'s
> `CapabilitiesNamespace.get()` unwraps these back into flat `string[]` /
> `number[]` before handing the typed `PulsarCapabilities` to callers.

### Multi-track audio (`#168`)

`PULSAR_AUDIO_TRACKS` creates *N* `ffmpeg_aac` encoders, encoder *i* bound to
libobs mixer index *i*. `PULSAR_{STREAM,RECORD,REPLAY}_AUDIO_TRACKS` then pick
which of those tracks each output carries — the antenna, the recording and the
replay buffer have no reason to agree, and nothing forces them to.

Everything defaults to the pre-`#168` wiring: **one** encoder, on track 1, at
slot 0 of the three outputs. A spawn that sets none of these variables is
byte-for-byte what it was.

```
PULSAR_AUDIO_TRACKS=3
PULSAR_AUDIO_BITRATE_2=96
PULSAR_STREAM_AUDIO_TRACKS=1,3      # slot 0 -> track 1, slot 1 -> track 3
PULSAR_RECORD_AUDIO_TRACKS=1,2,3
PULSAR_REPLAY_AUDIO_TRACKS=2
```

Two facts a consumer must not conflate:

- **A track is bound** — an encoder for it sits in one of the output's slots.
  `GetAudioTracks` and `capabilities.audio_tracks.tracks` answer that, and
  `SetInputAudioTracks` judges an enable request against it (`#157`).
- **A track is fed** — an input's audio actually reaches that mix. Nothing on
  the input side can establish this: `obs_source_set_audio_mixers()` writes the
  bit whatever anything downstream carries, and libobs hands every fresh source
  `audio_mixers = 0xFF`, so `GetInputAudioTracks` reports tracks as enabled that
  reach no encoder at all. `MeasureAudioTrackFlow` is the read that answers it,
  taken on the very bus the encoder is attached to — an encoder created with
  `obs_audio_encoder_create(…, mixer_idx, …)` and the probe's raw callback are
  both registered as inputs of `obs->audio.mixes[mixer_idx]`.

A track can be bound and fed nothing (no input routed to it), or fed and bound
to nothing (an input's default `0xFF` mixer mask on a spawn that binds one
encoder). `MeasureAudioTrackFlow` reports both halves side by side: `peak` /
`frames` for the flow, `encoder_bound` for the binding.

### Destination kinds

`CreateDestination` accepts one of four kinds. Each has its own
validation and lifecycle.

| Kind | URL | Key | Output type | Notes |
|---|---|---|---|---|
| `rtmp_custom` | required, `rtmp://` or `rtmps://` | required | `rtmp_output` | Generic RTMP — your private ingest, a co-host's RTMP, an OBS-compatible CDN. |
| `vod_local` | required, file path with `.mp4` extension | unused | `ffmpeg_muxer` | Local MP4 archive. Path is created if missing; existing file is overwritten. |
| `twitch` | **server-pinned** (Pulsar picks the closest Twitch ingest) | required | `rtmp_output` | The client's `url` field, if provided, is ignored. The server resolves and pins a Twitch ingest URL on `CreateDestination`; the resulting URL is what `GetDestinations[i].url` shows. |
| `youtube` | **server-pinned** (YouTube's primary RTMPS ingest) | required | `rtmp_output` | Same contract as `twitch`: the client's `url` is never read, the server pins its own ingest. |

Named-platform kinds (`twitch`, `youtube`) are pinned, not merely
defaulted: the stream key is a bearer credential for an account Pulsar
does not own, so it may only ever be handed to an ingest this binary
holds as a constant — never to a URL that arrived over the wire (ADR 010
§3.3 R1). Both pinned URLs are `rtmps://`, enforced at compile time.
A caller that wants to choose its own server uses `rtmp_custom`, whose
key is theirs to give away.

### Events

All events are delivered via the v5 `VendorEvent` opcode. The envelope
includes `vendorName: "pulsar"`, `eventType`, and `eventData`.

| Event | Trigger | Payload |
|---|---|---|
| `BitrateAdjusted` | The adaptive worker changed the encoder bitrate (after a drop spike or a recovery climb). | `bitrate`, `target`, `floor`, `reason: "drops" \| "recovery"`, `drop_ratio`, `session` |
| `OutputFailed` | An output (the legacy stream, virtualcam, or a multi-stream destination) that had already reached the active state left it other than on request (ADR-005 §3.4/§3.5). Never emitted for a client-requested or delay-drained graceful stop, and never for a start-of-attempt failure — see the authority split below. | `output`, `phase: "active"`, `code` (`OBS_OUTPUT_*`), `last_error`, `reason_class`, `session` |
| `OutputAttemptSettled` | A go-live attempt on an output settled — success included — exactly once per attempt and per destination (ADR-005 §3.5, issue #186). | `output`, `destination`, `attempt` (1-based, monotonic per destination), `outcome: "live" \| "failed"`, `reason_class` (closed set below; key **absent**, not `null`, when `outcome` is `"live"`), `code`, `last_error`, `duration_ms`, `session` |

`session` (all three events, ADR-005 §3.3) is the same id printed on the
`PULSAR_SESSION <id>` stdout line at boot (§"READY handshake" above /
`PRISM-EMBEDDING.md`) — `PULSAR_SESSION_ID` echoed verbatim if set,
otherwise generated. Never renamed or retyped an existing field to add it.

The v5 baseline events (`StreamStateChanged`, `RecordStateChanged`,
`InputCreated`, …) are emitted unchanged by `pulsar-websocket`.

#### Authority split — `OutputAttemptSettled` vs `OutputFailed` (ADR-005 §3.5)

The two events never describe the same fact:

- `pulsar:OutputAttemptSettled` is authoritative for the retry decision. It
  covers the attempt itself — synchronous refusal, or an asynchronous
  connect/auth failure before the output ever reached active — and success.
  A consumer decides whether to retry from this event alone, with no
  correlation window.
- `pulsar:OutputFailed` is authoritative for failures **while already live**
  — an output that reached active and then dropped. It is never emitted for
  a start-of-attempt failure any more (that used to be `phase: "start"`;
  `phase` is now always `"active"`), and `OutputAttemptSettled` is never
  emitted for a mid-diffusion drop.

A client-cancelled attempt that is stopped before ever reaching active
(`code == 0`, no active state reached) settles neither event: `code 0` has no
`reason_class` (it is libobs' success sentinel, not a failure) and RC7's own
contract already treats a requested stop as carrying no failure signal.

### Failure diagnosis — `reason_class` (ADR-005 §3.4, issue #182)

`OutputFailed.reason_class` is a **closed set of seven values**, classified in
`plugins/pulsar-output-classify/pulsar-output-classify.h` from the failing
output's `(is_local_output, code, last_error)`. `unknown` is a legitimate,
expected value — approximating a class here would reopen the log-scraping
this event exists to end (ADR-005 R4).

| `reason_class` | Sens |
|---|---|
| `auth_rejected` | The ingest rejected invalid or revoked credentials. |
| `ingest_unreachable` | No connection was established. Check DNS, routing, port and server availability. |
| `ingest_dropped` | The connection dropped after opening, before or during publication. |
| `encoder_failed` | Encoder startup or operation failed. |
| `config_rejected` | libobs rejected the configuration before connecting. |
| `disconnected_local` | A local output such as the virtual camera stopped abnormally. |
| `unknown` | Aucune classe ne s'applique. `last_error` brut joint tel quel. |

#### Correspondence table — RC5

ADR-005 RC5 requires every signature `Prism/src/main/broadcast-url.ts` scans
for (`PERSISTENT_RTMP_SIGNATURES`, `TRANSIENT_RTMP_SIGNATURES`) to land on
exactly one `reason_class`, with no orphan. Produced once from the state of
that consumer as of this issue (2026-08-10) — **not maintained** going
forward (excluded from this issue's scope; a signature added to
`broadcast-url.ts` later without a matching row here is a known, accepted
gap until a follow-up issue owns the table's upkeep).

| Prism signature (`broadcast-url.ts`) | `reason_class` |
|---|---|
| `PERSISTENT_RTMP_SIGNATURES`: `/unauthor/i` | `auth_rejected` |
| `PERSISTENT_RTMP_SIGNATURES`: `/\binvalid (stream )?key\b/i` | `auth_rejected` |
| `PERSISTENT_RTMP_SIGNATURES`: `/authenticat/i` | `auth_rejected` |
| `PERSISTENT_RTMP_SIGNATURES`: `/403\b/i` | `auth_rejected` |
| `TRANSIENT_RTMP_SIGNATURES`: `/rtmp[^\n]*failed[^\n]*-3\b/i` | `ingest_dropped` (`OBS_OUTPUT_INVALID_STREAM`, code `-3`) |
| `TRANSIENT_RTMP_SIGNATURES`: `/rtmp[^\n]*-3\b/i` | `ingest_dropped` (`OBS_OUTPUT_INVALID_STREAM`, code `-3`) |
| `TRANSIENT_RTMP_SIGNATURES`: `/connect failed[^\n]*-3\b/i` | `ingest_dropped` (`OBS_OUTPUT_INVALID_STREAM`, code `-3`) |

The three transient signatures all key on the numeric `-3` libobs prints for
`OBS_OUTPUT_INVALID_STREAM` (RTMP connect succeeded, the server then refused
`createStream`/publish before any frame flowed) — Prism's own comment on
`TRANSIENT_RTMP_SIGNATURES` describes exactly this case ("the ingest
momentarily refuses a fresh connection… distinct from an auth failure").
Mapping code `-3` to `ingest_dropped` rather than `ingest_unreachable` is a
judgment call, not a certainty: the connection *was* established at the RTMP
layer, then the stream was refused before diffusion could start, which reads
closer to "established then lost" than to "never connected". See
`pulsar-output-classify.h`'s inline comment on this case.

No Prism signature maps to `ingest_unreachable`, `encoder_failed`,
`config_rejected`, `disconnected_local`, or `unknown` — Prism does not scrape
stdout for those cases (`OBS_OUTPUT_CONNECT_FAILED` produces no distinctive
log text `broadcast-url.ts` looks for). That is not an orphan in the RC5
sense (every *Prism* signature has a class); it means those four classes are
reachable from Pulsar's structured event but were previously invisible to
Prism's scraping entirely.

### Program encoder scene hints

In this source build, the `pulsar` vendor accepts `SetSceneHints` through
`CallVendorRequest`. Send one Program map from a single producer. A hint
cannot commit a Take or independently force an IDR.

```json
{
  "vendorName": "pulsar",
  "requestType": "SetSceneHints",
  "requestData": {
    "frame_id": 42,
    "regions": [
      {"left": 32, "top": 32, "right": 300, "bottom": 96, "priority": 0.1, "class": "text"}
    ],
    "cut": false,
    "complexity": 0.1
  }
}
```

Use a nonnegative, nondecreasing frame ID and 1–16 regions. Each rectangle
must have integer coordinates between 0 and 16384, fit the encoder and
span at least 16 pixels per side. The [vendor](../plugins/pulsar-multi-stream/src/plugin-main.cpp)
rejects priorities outside ±0.3. Optional classes are `text`, `background`
and the empty string. Optional complexity ranges from zero to one.
The [frontend validator](../plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h)
also checks ordering. Refresh static hints inside the 500 ms lifetime.

Read `accepted`, `applied_regions` and `reason`. The response may also
identify `encoder_family`. Acceptance alone cannot establish the number
of applied regions or a change in decoded quality. Check the [sender
contract](encoder-bench/phase3/roi-solar/SOLAR-EMITTER-INTERFACE.md) and
[encoder validation](encoder-bench/SYNTHESE-OBJECTIF-2.md) for experiments.

## `pulsar-scene:*` vendor namespace

A second, distinct vendor name — `pulsar-scene`, owned by the
`pulsar-scene-source` plugin, not `pulsar-multi-stream`. obs-websocket's
`vendor_register_cb` rejects a second `vendor_register` call under the
same name, so each Pulsar plugin that needs vendor requests owns its
own namespace.

```jsonc
{
  "op": 6,
  "d": {
    "requestType": "CallVendorRequest",
    "requestId": "<client-correlation-id>",
    "requestData": {
      "vendorName": "pulsar-scene",
      "requestType": "SetCaptureSource",  // or GetCaptureSource
      "requestData": { /* request-specific fields */ }
    }
  }
}
```

| Request | Purpose | Request fields | Response fields |
|---|---|---|---|
| `SetCaptureSource` | Replace the active capture source with a fresh `browser_source` on the current frontend scene, removing any previously-installed Pulsar-managed capture item (`PulsarCapture` from `pulsar-frontend-stub`, or a prior `PulsarSceneSource`) **from every scene**, not only the current one. See *Browser sources — control level and lifecycle* below. | `kind` (only `"browser_source"` supported), `url`, `width?` (default `1920`), `height?` (default `1080`), `fps?` (default `60`), `reroute_audio?` (default `false`), `css?` | `kind`, `url`, `width`, `height`, `fps`, `reroute_audio`, `removed_prior: int`, `error?` |
| `GetCaptureSource` | Return the active capture source state. | — | `kind` (`"browser_source"` after a successful `Set`, else `"window_capture"` — `pulsar-frontend-stub`'s boot default), `url?`, `width?`, `height?`, `fps?`, `reroute_audio?`, `last_change_unix: int` (`0` if never set), `error?` |

**Errors** (`SetCaptureSource`) :

| `error` | When |
|---|---|
| `"kind_not_supported"` | `kind` is anything other than `"browser_source"`. |
| `"url_required"` | `url` missing or empty. |
| `"browser_source_unavailable"` | `pulsar-browser` (obs-browser fork) not loaded — a non-`-Full` build. |
| `"no_current_scene"` | `obs_frontend_get_current_scene()` returned null. |
| `"current_source_not_a_scene"` | The frontend's "current scene" source didn't unwrap into an `obs_scene_t`. |
| `"scene_add_failed"` | `obs_scene_add` returned null. |

Full detail: `plugins/pulsar-scene-source/README.md`.

## Browser sources — control level and lifecycle

Normative. Issue #158 / ADR Prism 028 §3.2. Applies to **every** browser
source Pulsar creates, whichever path created it.

### Control level — pinned to `None`, always

A page loaded in a browser source runs **inside the broadcast process**. Left
alone, obs-browser hands it a `window.obsstudio` object whose reach is set by
`webpage_control_level`, and upstream's default (`ReadObs`) is already enough
for that page to read this process's **streaming / recording / replay-buffer /
virtual-cam status**. One level up (`ReadUser`) it reads the **scene list** and
the **current scene**; at `Advanced` it **switches the program scene**.

Pulsar loads third-party pages by design — partner overlays, sponsor widgets,
Solar compositions built from authored scenes. So:

- **`webpage_control_level` is pinned to `0` (`ControlLevel::None`) on every
  path that can hand obs-browser a settings object**, explicitly, never
  inherited:
  - `pulsar-scene:SetCaptureSource` (`pulsar-scene-source/src/plugin-main.cpp`),
  - the v5 `CreateInput` request (`pulsar-websocket`, `Obs_ActionHelper.cpp`),
  - the v5 `SetInputSettings` request, **both** `overlay=true`
    (`obs_source_update`) and `overlay=false` (`obs_source_reset_settings`).
    Creation is not the whole surface: this request re-writes the very key the
    creation pin set, on a source that is already live, and the `overlay=false`
    branch clears the user settings before applying. Pinning only at creation
    would be self-cancelling.
- All three go through one function,
  `Utils::Obs::ActionHelper::PinBrowserControlLevel` — one policy, one
  implementation.
- On the v5 paths the pin **overrides the request**. A request carrying
  `webpage_control_level` is logged and pinned back to `None` anyway. Nothing
  in Zab reads `window.obsstudio`, so there is no named need to honour; raising
  the level for one would be a reviewed code change here, not a wire field.
  The threat this answers is not a hostile client — a client on that socket
  already starts streams — but a **settings blob nobody chose**: a scene
  collection imported into Prism, an overlay template copied from an OBS
  profile. That blob reaches `SetInputSettings` as easily as `CreateInput`.
- `DEFAULT_CONTROL_LEVEL` in `pulsar-browser` is `ControlLevel::None` too. That
  default is a **floor**, not the mechanism: it covers the one case with no
  creation call at all — a scene collection loaded from disk whose stored
  settings predate this rule.
- `None` still answers `getControlLevel()`, which returns `0`. A page can
  therefore *discover* it is sandboxed instead of hanging on a callback that
  never fires. Every other `window.obsstudio` getter answers `null`.

Gates: `scripts/check-webpage-control-level.py` (lint job — fails on any
creation *or* settings-update path that does not pin) and
`scripts/probe-webpage-control-level.py`
(offline probe suite — asserts, from inside a real CEF page, that the level is
`None` and that `getStatus` / `getCurrentScene` / `getScenes` return nothing).

### Lifecycle — kept while active, destroyed on swap

A browser source that survives keeps its **JS state**: timers, WebSocket
connections, accumulated DOM, anything the page chose to hold. The rule is
therefore stated in both directions.

**Kept alive while it is the active capture source, across program-scene
changes.** The managed source is created with `shutdown = false` and
`restart_when_active = false`. This is deliberate: Pulsar is scene-agnostic and
composes scene changes *inside* the page (Solar), so a program-scene change
must not tear CEF down — doing so would blank the antenna on every cut and
restart the page's animations. A page that is on air stays loaded.

**Destroyed, never parked, when the capture source is swapped.** Every
`SetCaptureSource` sweeps the Pulsar-managed capture items (`PulsarSceneSource`,
`PulsarCapture`, and libobs's de-dup variants of those names) out of **every
scene libobs knows** — not just the current frontend scene — renaming each out
of the canonical name synchronously before removing its scene item. Once no
scene references it, the source's refcount reaches zero, libobs frees it and
the CEF browser goes with it.

The "every scene" part is the point. Sweeping only the current scene left a
page stranded on a scene the operator had since left: invisible in the program
mix, absent from `GetCaptureSource`, and still running — with its JS state,
its timers and its network access — for the rest of the session. Scenes beyond
the boot one are reachable over the v5 wire (`CreateScene`), so that was a
reachable state, not a hypothetical one.

There is no third regime: a Pulsar-managed browser source is either the active
capture source, or gone. `removed_prior` in the `SetCaptureSource` response is
how many items that swap retired.

## Recording — manual split and chapter markers

Until `#169` the two frontend entry points behind these requests
(`obs_frontend_recording_split_file`, `obs_frontend_recording_add_chapter`)
were stubbed to an unconditional `false`: the requests were registered
and advertised, but could only ever fail. They now **delegate to the
recording output's proc handler**, the way upstream does, and every
refusal carries its cause.

| Request | Behaviour |
|---|---|
| `SplitRecordFile` | Closes the current file and opens the next one, **without stopping the recording**. Success means the muxer armed the split; the switch itself lands on the next keyframe and is announced by the `RecordFileChanged` event, whose `newOutputPath` is the file now being written. |
| `CreateRecordChapter` | **Always refused on this build**, with the cause named — see below. |

**File splitting is enabled on the record output, thresholds are not.**
`recording_start` posts `split_file: true` alongside `directory` /
`format` / `extension`, because the muxer builds the *next* file name
from those three keys and not from `path`. Both automatic thresholds
(`max_time_sec`, `max_size_mb`) stay at `0`, so **nothing splits by
itself**: the only trigger is an explicit `SplitRecordFile`. Split files
follow the same `pulsar-<CCYY><MM><DD>-<hh><mm><ss>.mp4` template as the
first one, in `PULSAR_RECORD_DIR`.

**Chapter markers are not available.** Chapters exist only on OBS's
hybrid-MP4 output (`mp4_output`); Pulsar records through `ffmpeg_muxer`,
which does not expose the `add_chapter` procedure at all.
`CreateRecordChapter` therefore fails — `RequestProcessingFailed` — with
a `comment` **naming the output and the missing procedure**, not
upstream's generic "verify that the output being used supports chapter
markers". Changing the recording container to gain chapters is a
separate decision, not a defect of this path.

Both requests refuse rather than pretend, and the refusal is never mute
(ADR Prism 026 §3.2): the frontend publishes the cause through
`obs_output_set_last_error()` on the record output, and the request
reads it back verbatim into its `comment`. The refusals you can meet:

- no recording running — `OutputNotRunning` (the request's own guard);
- recording paused — the split/chapter would apply to a frozen timeline;
- the output does not expose the procedure (chapters, always; splitting,
  never on this build);
- file splitting disabled on the output (cannot happen while
  `recording_start` sets it, kept as a real refusal rather than an
  assumption).

`scripts/probe-record-split.py` (offline suite) holds the contract: it
proves the split **on disk** — two files, plus the `RecordFileChanged`
event — and that the chapter refusal names its cause.

## Replay buffer

`pulsar-frontend-stub` creates a replay-buffer output (`PulsarReplay`) at
boot **and wires it**: it borrows the exact same video/audio encoders
already bound to the record and stream outputs — *encode-once / fan-out*,
so arming the buffer adds **no** encoder to the process — and carries real
settings (directory, filename template, `max_time_sec`, `max_size_mb`).

No `pulsar:*` request is involved. The capability is driven entirely by
the **six v5 baseline requests**, which Pulsar has always compiled
(`RequestHandler.cpp:158-163`) and which now do what they say:

| Request | Behaviour |
|---|---|
| `GetReplayBufferStatus` | `outputActive` — `true` once armed. |
| `StartReplayBuffer` | Arms the buffer. **On-air only**, see below. |
| `StopReplayBuffer` | Disarms. |
| `ToggleReplayBuffer` | Arm/disarm. |
| `SaveReplayBuffer` | Flushes the buffered packets to an MP4 under the recording directory. Asynchronous: the file exists once the `ReplayBufferSaved` event fires. |
| `GetLastReplayBufferReplay` | `savedReplayPath` — the real path of the last saved replay (empty string until the first save of the session). |

**On-air only.** The buffer feeds off the shared encoders, which run only
while the stream or the recording output is active. `StartReplayBuffer`
issued with the encoders idle **fails** with `OutputNotRunning` and a
`comment` naming that exact cause (#120) — *"the encoders are idle —
nothing is streaming or recording…"* — rather than silently spinning an
encoder up for a partial, off-air pipeline, or reporting success on a
buffer that never started. The refusal is Pulsar's own, decided before
`obs_output_start`, so the stub publishes the cause through
`obs_output_set_last_error()`: the verification reads it off the output
like any libobs-recorded cause, and never falls back to a generic
message. Arm after go-live, disarm at stop.

Memory cost is `max_time_sec × (video + audio bitrate)`, held in RAM and
capped by `max_size_mb` — ~23 MB at 30 s / 6 000 kbps.

## Environment variables (`PULSAR_*`)

These are operator-controlled environment inputs, not values supplied by a
scene leaf or remote vendor request. Media settings are generally selected
at boot/output initialization; specific tracing and native switches may be
read by their owning component. Changing the parent environment does not
reconfigure an already running child.

| Variable | Read by | Default | Effect |
|---|---|---|---|
| `PULSAR_PORT` | `pulsar-headless` | `4455` | obs-websocket listen port. Rejected if outside `1..65535`. |
| `PULSAR_PASSWORD` | `pulsar-headless` | fresh 22-char random string | obs-websocket session password, seeded into `obs-websocket/config.json` before module load. |
| `PULSAR_SESSION_ID` | `pulsar-headless` | fresh 16-char random string | Correlation key (ADR-005 §3.3), echoed verbatim if set. Printed as `PULSAR_SESSION <id>` on stdout right before the `PULSAR_READY` sentinel; stamps every log line and every `pulsar:*` vendor event for the life of the process. |
| `PULSAR_WS_BIND` | `pulsar-websocket` | `127.0.0.1` | Address the obs-websocket server binds. The default keeps the v5 surface off the network entirely; any other value is an explicit decision and logs a warning when it is not a loopback address. Not persisted in `config.json`. |
| `PULSAR_FPS` | `pulsar-headless` | `60` | Output fps at boot. Supported rates are `24`, `25`, `30`, `48`, `50`, `60`, `120` and `144`. Unsupported rates fall back to 60 with a warning. |
| `PULSAR_RESOLUTION` | `pulsar-headless` | `1920x1080` | Base/output resolution, format `<W>x<H>`, up to `7680x4320`. Boot-fixed. |
| `PULSAR_CAPTURE_WINDOW` | `pulsar-frontend-stub` | unset | `window_capture` target, format `<title>:<class>:<exe>`. Unset ⇒ source produces black frames (pipeline still encodes/records). Superseded per-scene by `pulsar-scene:SetCaptureSource` when used. |
| `PULSAR_VIDEO_BITRATE` | `pulsar-frontend-stub` | `6000` (kbps) | Boot video bitrate, `200..50000`. Mutable live afterwards via `pulsar:SetVideoSettings`. |
| `PULSAR_VIDEO_ENCODER` | `pulsar-frontend-stub` | `x264` | Encoder family: `x264`\|`nvenc`\|`qsv`\|`amf`\|`auto`. Resolved against the live `obs_enum_encoder_types()` set; unavailable/unknown/null-create fall back to `obs_x264` with diagnostics. Boot-fixed, no live swap (ADR 004 §3.1-3.2/§3.4). |
| `PULSAR_VIDEO_RATE_CONTROL` | `pulsar-frontend-stub` | `CBR` | `CBR`\|`VBR`\|`CQP`, only applied when a non-fallback encoder binds. |
| `PULSAR_VIDEO_PROFILE` | `pulsar-frontend-stub` | `high` | `baseline`\|`main`\|`high`. |
| `PULSAR_VIDEO_KEYINT_SEC` | `pulsar-frontend-stub` | `2` | Keyframe interval, `0..20` seconds. |
| `PULSAR_STUDIO_PIPE` | `pulsar-continuum` | unset | Enable one Windows local Studio input. Use a distinct random 16–48 character pipe ID per renderer. |
| `PULSAR_STUDIO_CLOCK` | Studio and frontend | unset | Shared 16-digit lowercase hex show ID for Studio all-IDR handoff. The local H.264 SEI carries this public ID and the selected tick. Use [Theseus](../trinity/theseus/README.md) with `--preserve-cadence` to consume and strip the tag. |
| `PULSAR_STUDIO_INTRA` | `pulsar-frontend-stub` | `0` | With `PULSAR_STUDIO_PIPE`, request one keyframe per frame on OBS NVENC H.264 or x264. Overrides the GOP interval. Studio NVENC uses a single pass with adaptive quantization off. These settings increase the bitrate needed for the same quality. See [Studio](../trinity/studio/README.md). |
| `PULSAR_VIDEO_PRESET` | `pulsar-frontend-stub` | family-specific | Validated against the preset set of the resolved encoder family — x264 `ultrafast..veryslow` (default `veryfast`), NVENC `p1..p7` (`p5`, written to `preset` on `obs_nvenc_h264_tex` but to **`preset2` on the compat ids `jim_nvenc` / `ffmpeg_nvenc`** — the property name is resolved per encoder id, not per family), **QSV `TU1..TU7` (`TU4`, written to the `target_usage` property, not `preset`)**, AMF `speed`/`balanced`/`quality` (`balanced`). Matched case-insensitively, applied in the canonical spelling `capabilities.encoder_families` publishes; unknown value ⇒ family default (logged). |
| `PULSAR_NVENC_LOW_LATENCY` | `pulsar-frontend-stub` | enabled for NVENC | Selects NVENC `tune=ull` while preserving the historical preset, multipass, lookahead and B-frame compression tools. Explicit `0`, `false`, `off` or `no` restores the historical HQ tune; malformed values fail closed to HQ and are logged. This switch does not alter audio routing. |

| `PULSAR_AUDIO_BITRATE` | `pulsar-frontend-stub` | `160` (kbps) | Default `ffmpeg_aac` bitrate for every track, `32..512`. Mutable live via `pulsar:SetVideoSettings` while the audio encoders are idle. |
| `PULSAR_AUDIO_TRACKS` | `pulsar-frontend-stub` | `1` | Number of audio encoders created, `1..6` (`MAX_AUDIO_MIXES`). Encoder *i* is bound to libobs mixer index *i*, i.e. track *i+1*. Out of range ⇒ warning + `1`. Boot-fixed. |
| `PULSAR_AUDIO_BITRATE_<n>` | `pulsar-frontend-stub` | `PULSAR_AUDIO_BITRATE` | Per-track bitrate override for track *n* (`1..PULSAR_AUDIO_TRACKS`), `32..512`. |
| `PULSAR_STREAM_AUDIO_TRACKS` | `pulsar-frontend-stub` | `1` | Tracks the **streaming** output carries, as a comma-separated list of 1-based track numbers (`1,3`). Unknown numbers and duplicates are dropped with a warning; an empty result falls back to `1`. The slot each track lands on is its rank in this list. |
| `PULSAR_RECORD_AUDIO_TRACKS` | `pulsar-frontend-stub` | `1` | Same, for the **recording** output. |
| `PULSAR_REPLAY_AUDIO_TRACKS` | `pulsar-frontend-stub` | `1` | Same, for the **replay buffer** output. |
| `PULSAR_DESKTOP_AUDIO_DEVICE_ID` | `pulsar-frontend-stub` | `"default"` | `wasapi_output_capture` device id (mixer channel 1). |
| `PULSAR_MIC_DEVICE_ID` | `pulsar-frontend-stub` | unset (source not created) | `wasapi_input_capture` device id (mixer channel 3) — opt-in, since mic devices are absent on CI/servers. |
| `PULSAR_PROCESS_AUDIO_NAME` | `pulsar-frontend-stub` | unset (source not created) | Executable name for `wasapi_process_output_capture` (mixer channel 2, per-process loopback). Requires Windows 10 19041+ / recent win-wasapi; tolerated as unavailable otherwise. |
| `PULSAR_RECORD_DIR` | `pulsar-frontend-stub` | `<cwd>/recordings` | Recording output directory, created lazily on first `recording_start`. Replay saves land here too. |
| `PULSAR_RECORD_CONTAINER` | `pulsar-frontend-stub` | `mp4` | Recording container, `mp4`\|`mkv` (case-insensitive). Applied to the first file's extension and to every file `SplitRecordFile` produces afterwards, from the same value. Out of range ⇒ warning + default. Boot-fixed (issue #166). |
| `PULSAR_REPLAY_MAX_TIME_SEC` | `pulsar-frontend-stub` | `30` | Replay buffer depth in seconds, `10..300`. Out of range ⇒ warning + default. Boot-fixed. |
| `PULSAR_REPLAY_MAX_SIZE_MB` | `pulsar-frontend-stub` | `512` | Replay buffer RAM cap in MB, `16..8192`. Out of range ⇒ warning + default. Boot-fixed. |
| `PULSAR_STINGER_ASSET` | `pulsar-frontend-stub` | `<cwd>/../../data/pulsar/stinger-demo.webm` | Local path to the stinger media asset (never leaf/network-derived, ADR 003 Amendment 2 §A2.1). |
| `PULSAR_NATIVE_STINGER` | `pulsar-frontend-stub` | off | Truthy set `1`/`true`/`on`/`yes` (case-insensitive) enables the dormant OBS-native stinger compositing path (#67); default off means the M10 transition renders via Solar/CEF overlay and OBS only hard-cuts. Security invariant: env-only, never leaf-reachable (Bastion #76, ADR 003 §A4.5 R1′·R7). |
| `PULSAR_DUAL_LANE_TRANSITIONS` | `pulsar-frontend-stub` | off | Truthy set `1`/`true`/`on`/`yes` enables the #250 Fade/Stinger composition above the stable dual-lane Cut. This is independent of `PULSAR_NATIVE_STINGER`; unset or malformed values preserve Cut and never rebind an active `video_t`. |
| `PULSAR_ADAPTIVE_BITRATE` | `pulsar-multi-stream` | enabled | Set to `off`/`0`/`false` to disable the adaptive bitrate worker at start. |
| `PULSAR_OUTPUT_VERIFY_MS` | `pulsar-websocket` | `250` (ms) | Upper bound of the post-action state poll behind the start/stop verification above (`0..2000`; out-of-range ⇒ default with a warning). Only the non-nominal paths ever reach it — an output that activates inside `obs_output_start` settles on the first read. |


### Runtime isolation and diagnostics

| Variable | Default / scope | Effect |
|---|---|---|
| `PULSAR_RUNTIME_INSTANCE_ID` | Generated native identity | Must match `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`; names runtime resources and excludes concurrent identity reuse. |
| `PULSAR_RUNTIME_ROOT` | Native per-user state root | Root for runtime identity leases and default runtime directories. |
| `PULSAR_RUNTIME_DIR` | Native `<state-root>/runtimes/<id>`; wrappers create a private temporary directory unless explicit | Private cwd/configuration. Explicit caller-owned directories are not removed by wrapper cleanup. |
| `PULSAR_LEGACY_ALIAS` | Bootstrap policy | `dedicated` avoids the legacy camera singleton; `required` refuses startup if the alias lease cannot be acquired. See the canary runbook for modes. |
| `PULSAR_LEGACY_ALIAS_LEASE_ROOT` | State-root leases directory | Selects the legacy alias lease location; ownership/collision rules still apply. |
| `PULSAR_LOG_DIR` | Runtime `logs/`, then historical local-app-data fallback | Overrides the bounded native log sink. |
| `PULSAR_DUAL_LANE_ENABLED` / `PULSAR_DISABLE_DUAL_LANE` | Dual lane enabled | Controlled compatibility/rollback selection; see [canary](runbooks/pulsar-dual-lane-canary.md). |
| `PULSAR_DIRECTSHOW_LEASE_TELEMETRY` | Off | Watcher counters; no per-frame event open/wait. |
| `PULSAR_DIRECTSHOW_TRACE_PATH` | Unset | Separate DirectShow trace sidecar. |

Native startup defaults to port 4455 when not otherwise selected by its
runtime policy. Node wrappers normally allocate a free port before spawn;
their explicit per-call environment can pin it. Neither the port nor a
directory name alone constitutes readiness: startup and authenticated
WebSocket connection must succeed.

`PULSAR_SESSION_ID` is the log/event correlation key; it is distinct from
the validated resource namespace `PULSAR_RUNTIME_INSTANCE_ID`.

The legacy Stinger fallback above is cwd-relative. With private cwd, use an
**absolute** `PULSAR_STINGER_ASSET` path to a retained asset. Do not assume
the package's data directory is resolved by that historical expression.

### Performance and trace controls

| Variable | 3.0.0 selection |
|---|---|
| `PULSAR_RAW_CURRENT_READBACK` | Unset: automatic only on qualified Windows physical-GPU CPU NV12 1080p60 mixes without GPU encoding. `0`: historical staging; `1`: explicit diagnostic override. |
| `PULSAR_RETURN_TRANSPORT` | CPU default; `d3d11` requests the private-helper path with capability gates and CPU fallback. |
| `PULSAR_DSHOW_FRESH_FRAME_POLL` | Experimental, off unless selected. |
| `PULSAR_NVENC_READY_DRAIN` | Experimental, off unless selected. |
| `PULSAR_NVENC_ASYNC_OUTPUT` | Experimental, off unless selected. |
| `PULSAR_TRACE_PATH` | Unset: correlated producer trace disabled. |
| `PULSAR_TRACE_SIGNALS` | `all`, `none`, or a validated CSV subset; unset selects all signals when tracing is otherwise enabled. |
| `PULSAR_TRACE_PACKET_CONTENT` | Explicit diagnostic payload audit; adds work and is not a normal broadcast requirement. |

Signal names are `program`, `preview`, `raw`, `borrowed`, `gpu`,
`queues`, `encoder_frame_ready`, `program_return_readback`,
`encode_callback_enqueue`, `output_mux_enqueue`,
`interleaver_mutex_wait` and `socket_send`.

The harness also configures trace session, host/GPU/topology, resource mode,
append/interval, warmup and correlation-key inputs. Follow the
[trace contract](runbooks/probe-take-latency.md) for a complete reproducible
campaign. Never publish its HMAC key. Enabling one counter does not establish
receiver arrival or decoded-content latency.

See [libobs changes](LIBOBS-CHANGES.md) for exact patch ownership, selection
gates and rollback, and the [NVENC quality study](issue-253-nvenc-chain-study.md)
for measured limits. `PULSAR_NVENC_LOW_LATENCY` selects the ULL tune; it does
not automatically enable the ready-drain/asynchronous experiments.


## Adaptive bitrate worker — operational notes

The worker samples `obs_output_get_total_frames` and
`obs_output_get_frames_dropped` across all active destinations on a 2 s
interval.

- **Drop detected** (`drop_ratio > threshold`): scale bitrate down,
  emit `pulsar:BitrateAdjusted` with `reason="drops"`.
- **Stable window** (15 consecutive ticks without drops): attempt a
  climb back toward `target_kbps`, emit
  `pulsar:BitrateAdjusted` with `reason="recovery"`.
- **Floor**: 30 % of the target by default. The worker will not drop
  below this — better drops than encoding garbage.
- **Disable**: `pulsar:SetAdaptiveEnabled { enabled: false }` pauses
  sampling. The encoder stays at whatever bitrate the worker last
  applied. Re-enabling resets `stable_ticks` to 0 so the loop
  re-warms before any climb.

The encoder's *configured* bitrate (`current_kbps`) and the *target*
the worker tries to maintain (`target_kbps`) drift apart during a
sustained drop event; they re-converge during recovery.

## Authentication details

- v5 challenge/response — `sha256(base64(sha256(password + salt)) + challenge)`.
- By default Pulsar binds `127.0.0.1` only. Connections from non-loopback addresses
  are refused at the socket layer — there is no listener for them. This
  is enforced in `plugins/pulsar-websocket` (`Config.h` `BindAddress`,
  `WebSocketServer::Start`) and asserted by
  `scripts/probe-loopback-bind.py`, which connects to this host's own LAN
  address on the same port and requires the connect to fail.
- `PULSAR_WS_BIND` overrides the address (e.g. `0.0.0.0`, `::1`, a
  specific interface). A non-loopback value logs a warning at start: the
  whole v5 surface, including the stream egress path, then sits behind
  the session password alone. Env only — never read from
  `config.json`, so a stale or tampered config cannot widen the bind.
- The same `password` is honoured across reconnects within a single
  Pulsar lifetime. After a `pulsar.exe` restart the password rotates
  (unless pinned via `PULSAR_PASSWORD`).

## Stability guarantees

- **v5 baseline** is considered stable across Pulsar minor versions.
  Breaking v5 changes happen only when upstream obs-websocket itself
  breaks them.
- **`pulsar:*` extensions** follow Pulsar's semver. Major bumps may
  rename or remove `pulsar:*` requests; minor bumps add new ones;
  patch bumps fix bugs without behavioural change.
- The `PULSAR_READY` sentinel format is stable and will not change
  without a major bump.
- Boot env var names (`PULSAR_*`) are stable and will not change
  without a major bump.
