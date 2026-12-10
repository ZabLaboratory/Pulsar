# pulsar-browser

The full distribution's headless CEF browser-source implementation, maintained
from obs-browser source. It builds `pulsar-browser.dll` and
`pulsar-browser-page.exe`. It is distinct from the nested upstream
obs-browser patch in [patches/](../../patches/README.md).

## Why a maintained fork

OBS Studio browser integration assumes UI surfaces and lifecycle conventions
that a headless media process does not provide. Pulsar removes browser
docks/tooltips and Qt UI linkage from this component while retaining the
`browser_source` model used by libobs and v5 clients.

The helper drops exported GPU-preference symbols and uses Pulsar's helper
name. Removing those symbols does not guarantee which adapter Windows selects.
CEF is built without its sandbox SDK and receives `--no-sandbox`; loaded
web content is therefore part of the application's trust decision.

## Current changes

| Area | Files / behavior |
|---|---|
| Build and helper | `CMakeLists.txt`, helper entry: explicit headless source/linkage, no browser Qt UI loop, correct runtime staging and no application FFI exports. |
| CEF command line | `browser-app.cpp`: required headless switches while preserving the supported GPU-accelerated path. |
| Software/accelerated render callbacks | `browser-client.cpp`: rendering behavior and callback admission coordinated with source/texture lifetime. |
| Render gate | `browser-render-callback-gate.hpp`: callback leases, pause/drain and close admission share synchronized ownership. |
| Async task lifetime | `browser-source-task-state.hpp`: posted tasks retain source ownership through destruction; late work cannot use a deleted BrowserSource. |
| Source lifecycle | `obs-browser-source.cpp/.hpp`: create/update/destroy and source-owned browser/task state. |
| Vision ready queue | `ready-texture-queue.hpp` and `ready-texture-order.hpp`: optional Windows D3D11 private capture pool, GPU completion checks and FIFO publication in the real source render callback. |
| Module shutdown | `obs-browser-plugin.cpp`: browser pre-shutdown barrier used by the headless bootstrap before libobs/audio teardown. |
| Webpage control | Managed sources are pinned to None by Pulsar's source-creation boundary; this plugin is not permission for a rendered page to control the engine. |

The fork is not byte-identical to upstream rendering/lifecycle code.
Source registration compatibility does not mean every internal implementation
or runtime capability is unchanged.

## Rendering paths

Accelerated offscreen rendering uses shared D3D11 textures on supported
hardware. The software path has separate deterministic handling and tests.
A source may be registered and a URL accepted while its frames are black,
frozen or stale; validate actual rendered/recorded output.

A no-physical-GPU hosted runner cannot establish accelerated CEF behavior.
Do not disable acceleration in the product merely to turn that missing proof
into a green test.

### Optional Vision texture reserve

The real `browser_source` settings accept `vision_ready_texture_queue: true`
(default `false`) and `vision_capture_fps: 288` (30–360, default 288). Enable
this on the Vision source only, through normal source creation or
`SetInputSettings`; the URL and source type remain unchanged. Set OBS's video
rate to 144 separately. The capture ceiling and the OBS output rate are
different clocks. Other browser sources keep their current capture/render
path. On this option's supported Windows accelerated D3D11 path, CEF's own
begin-frame scheduling uses the capture ceiling, independently of
`fps_custom`. This does not claim that Chromium produces 288 new images/s.

CEF shared handles are borrowed only during `OnAcceleratedPaint` (including
its supported legacy variant). Each admitted callback copies to a private
OBS texture before returning the handle. Eight pending textures plus the
displayed texture use at most 128 MiB (four-byte RGBA/BGRA formats only).
`D3D11_QUERY_EVENT` after that copy determines readiness, without blocking or
reading pixels back. `readyObservedNs` is taken after successful `GetData`.
All queue, query and immediate-context calls share OBS's graphics lock;
there is no second thread accessing its immediate context.

`BrowserSource::Render` exchanges the displayed texture pointer with the
oldest completed capture at most once per `obs_get_video_frame_time()`.
The previous displayed texture returns to the pool. Reusing it for later
copies is ordered after previously issued draws on the same D3D11 context.
There is no additional publication copy or wait in the output path. The
first publication requires four ready captures, or one ready capture after
a bounded 250 ms priming delay. A stable scene continues rendering the current
texture. Source teardown drains the existing callback gate before releasing
pending textures; a dimension/format change rebuilds the pool and records
abandoned pending captures. Unsupported formats/backends/allocation or GPU
query failures retain the ordinary source copy path. The request remains
visible in settings; `active:false` reports a fallback.

Queue pressure does not overwrite an admitted capture. An arriving CEF
callback is rejected if all eight pending slots are occupied; `full`
increases explicitly because the borrowed CEF resource cannot be retained
for a retry. A successful loss-free qualification therefore requires
`full:0`, `failures:0` and no unexpected increase in `abandoned`, alongside
independent output verification. Ordinals identify callbacks, not distinct
logical scene states: repeated CEF captures are admitted as separate
captures. The product performs no oracle/hash-based deduplication and does
not assert that every intermediate upstream scene state was captured.

The optional producer feedback is emitted at most 20 Hz from the ordinary
source tick, including an empty queue, through the public `visionTextureQueue`
`CustomEvent` (`event.detail`). There is no private callback hook. The state schema is
`pulsar.vision-texture-queue.v1`; `queued` counts completed FIFO captures,
`pending` includes in-flight copies, `capacity` is 8, `desired` is 4 and
`outputHz` follows OBS. A Vision presenter with `setTextureQueueState` can
regulate preparation from these facts. This source does not install a
private benchmark ACK, initial-scene oracle, or a replacement for Vision's
patch-transaction protocol. Without a producer that reacts to the reserve,
this bounded queue alone cannot promise sustained loss-free throughput.

Runtime-internal consumers holding the source may call its proc handler
`vision_texture_queue_stats` (`out string json`) for the same state without
executing page code. Counters are cumulative over the BrowserSource
lifetime: `received`, `admitted`, `published`, `repeated`, `full`,
`abandoned`, `failures`; `captureOrdinal` identifies the last publication.
`arrivalNs`, `readyObservedNs` and `publicationNs` use the monotonic OBS
clock. An actual display/draw, GPU completion of that display, scanout and
an encoded output remain distinct observations. Stats do not read pixels
and do not certify downstream completion.

The CPU scheduling contract is tested by
[`tests/ready-texture-order.cpp`](tests/ready-texture-order.cpp): priming,
isolated updates, pressure, completion ordering, wraparound and reset.
Compile as a standalone C++17 program, with failures active under `NDEBUG`.
The DLL must also be compiled against the matching libobs runtime ABI, and
the accelerated source must be qualified on hardware with actual output
pixels. A previous external FIFO bench is not evidence that this plugin
integration has passed those checks.

## Lifetime invariants

- Callback admission and destruction are coordinated; a callback cannot pass
  a validity check and then race texture destruction unchecked.
- A posted CEF task can outlive the OBS callback that posted it. Source-task
  ownership remains until the last admitted task releases.
- Browser close completion is observed before final source deletion.
- Native shutdown drains browser work before frontend/libobs/audio teardown.
  A failed barrier refuses unsafe continuation.

Hot-lane role exchanges preserve active producers; actual source replacement
and session shutdown have different ownership transitions.

## Runtime layout

The helper and CEF dependencies/resources belong together under
`obs-plugins/64bit/`. The build/packager removes upstream
`obs-browser.dll` and `obs-browser-page.exe` from the distribution so only
the Pulsar implementation registers the source.

Only the full bundle includes this capability. Preserve CEF locales/resource
files when restaging. Do not infer one exact cause from a helper exit code;
check dependency layout, duplicate loaders, rendering capability and logs.

## Source API and trust

The standard browser settings (URL, dimensions, FPS, CSS and audio routing)
remain the integration surface. Prefer the managed
[pulsar-scene helper](../pulsar-scene-source/README.md) for one composed page,
or the [scene-switch contract](../../scripts/contracts/scene_switch_v1/README.md)
for independent hot Preview/Program production.

Keep scene content/server within the application's intended trust boundary.
Webpage control None prevents that control surface; it is not equivalent to
a sandboxed renderer or a general security claim about arbitrary URLs.

## Validation and maintenance

The native shutdown/lifecycle tests force callback/task/close interleavings.
The [capture/PGM package](../../packages/capture-pgm-compat/README.md) tests
real healthy/black/frozen browser recordings when the native hardware path
is available. The full build/package and binary-export gate cover staging.

An upstream rebase must preserve all current lifecycle, render and control
invariants, not just the original “remove Qt and rename helper” edits.
Do not overwrite the fork with a blind recursive copy. Review the upstream
diff, apply changes in an isolated worktree, rebuild and requalify both
callback-level and real rendered-output paths.

### Private CEF qualification without a stream

`scripts/probe-cef-shutdown.py` complements the full two-browser/recording
integration test in `tests/pulsar-headless-shutdown/test_graceful_shutdown.py`.
It reuses M3's HTTP page, WebSocket protocol and decoded-pixel oracle, and the
group-composition probe's inherited shutdown-event process owner. The optional
`--with-audio` case reuses the full shutdown suite's synthetic looped WAV page.
It does not open physical audio devices or start an output.

Build the actual product browser targets with
`tests/pulsar-headless-shutdown/private-browser-build/CMakeLists.txt`, setting
`PULSAR_SOURCE_ROOT` to this worktree and `PULSAR_UPSTREAM_BUILD_DIR` to an isolated
build overlay. Its read-only `libobs`, `config` and `frontend` dependencies must
come from the same ABI as the supplied runtime and host. The product CMake writes
the module, helper and complete CEF resources into that overlay's `rundir`;
never point this output at an installed or shared runtime.

Run the probe with explicit `--runtime` (the known no-browser ABI base), `--host`,
`--browser-runtime` (the freshly built `obs-plugins/64bit` directory), and a new
canonical `--output` JSON path under the qualification unit's evidence directory.
The private copy must contain only `pulsar-browser.dll`, never the upstream
`obs-browser.dll` beside it. The source remains active through shutdown. Required
evidence includes real page pixels, one browser entering close, the drained
barrier, ordered CEF shutdown, exit zero and no forced termination. The audio
case also requires stream start/stop and quiescence before CEF teardown.

The report records native binary and browser-source hashes; logs redact the
private WebSocket password. Scratch runtime/state is removed after the owned
child exits. This proves a private CEF lifecycle, not installed Prism, Solar/LSDP
integration, physical captures, performance parity or streaming endurance.

License and upstream notices: see [LICENSE](../../LICENSE) and this source
tree's notices. The headless runtime distribution follows
[LICENSE-INVARIANTS.md](../../LICENSE-INVARIANTS.md).
