# OBS and libobs patch inventory

Use this reference to trace native behavior to a source diff. The
[component directory](../plugins/README.md) covers the worker, frontend
and modules maintained directly in Pulsar. The [build guide](DEVELOPMENT.md)
covers compilation and packaging.

| Target | OBS source | Series |
|---|---|---|
| [Windows](../patches/README.md) | `upstream` gitlink at `25ed780b7f392a1690dfca929cd57679959cf3ad` | [Windows script](../scripts/build-win.ps1) applies 63 root files and one nested browser file. |
| [Linux](../patches-linux/README.md) | [Linux script](../scripts/build-linux-fork.sh) pins `bd73b922891e56839b0bc86bdc519802802f9d68` | 23 shared files and 11 Linux files in explicit script order. |

Check `git ls-files --stage upstream` before rebuilding Windows. The pins
refer to the OBS fork in [.gitmodules](../.gitmodules). Resolve code already
in a pin against that checkout. This index covers the changes layered on top.
Rebuild all consumers of changed headers together. For rollback, select a
complete validated runtime or use a documented switch for a bounded comparison.

## Follow the active media path

- **Scene changes.** The [frontend](../plugins/pulsar-frontend-stub/README.md)
  admits a candidate and observes Preview. Patches 0009, 0045 and the view
  variant of 0046 implement the boundary swap and keep hot producers active.
  Match the committed frame ID and timestamp to the changed output image.
- **Encoding.** A packet can carry an earlier rendered picture. Compare
  content time, presentation time, interleaver wait, write time and decoded
  image separately. With `PULSAR_TAKE_IDR_MODE=patch62`, patch 0066 requests
  a subsequent keyframe. Invalid, uninitialized or unsupported encoders
  return false. Inspect actual keyframes and region quality on the selected
  hardware.
- **Returns.** DirectShow readers receive read-only CPU NV12 frames. With
  `PULSAR_RETURN_TRANSPORT=d3d11`, an internal helper handles the shared
  texture and readback. The producer remains the CPU writer. Linux uses
  [POSIX queues](../plugins/pulsar-linux-compat/README.md).
- **Source diagnostics.** See [WebSocket telemetry](../plugins/pulsar-websocket/README.md)
  for sample availability and memory scope, and [SDK discovery](../plugins/pulsar-nv-secure-load/README.md)
  for NVIDIA effect dependencies.

## Readback and presentation controls

Automatic current-surface readback requires Windows, a hardware graphics
adapter, no active GPU encoding on the mix and NV12 at 1920 × 1080 and
60/1 fps. `PULSAR_RAW_CURRENT_READBACK=0` selects staged readback.
Value `1` explicitly requests current readback. Verify audio alignment
after changing this setting.

The following experiments require an explicit choice. Test each on its
own and compare actual output for the same workload.

| Setting | Observation to collect |
|---|---|
| `PULSAR_DSHOW_FRESH_FRAME_POLL=1` | Program return freshness and consumer CPU cost |
| `PULSAR_NVENC_READY_DRAIN=1` | Ready-packet batches and encoder delay |
| `PULSAR_NVENC_ASYNC_OUTPUT=1` | Windows completion servicing, packet order and tail latency |
| `Pulsar.ProgramFrameLatency` on a Windows Program HWND | The requested latency budget of 1, 2 or 3 frames selects 2, 3 or 4 buffers on that marked waitable swap chain. Check the effective setting after recreation. |
| `Pulsar.ProgramPresentTrace` on the marked window | Check readiness refusals, Present results, DXGI completion counts and overflow in the 16,384-entry trace. |
| `PULSAR_EGL_SWAP_INTERVAL` on Linux | Compare EGL submissions at the default 0 or the optional 1 with compositor observations. |

The window properties are internal to the native display owner. An unready
swap chain skips a draw. Join completed DXGI counts to submissions because
statistics can lag. Scanout and distinct images on the display require
independent measurement.

## Windows and shared files

Each entry links to the exact diff and lists paths relative to its target.
Only 0006 targets the nested browser repository. **Shared** means the Linux
script also selects this file. It can still contain platform guards.
Files under `patches-linux` have their own entries below.

### [0006-obs-browser-software-osr-and-helper](../patches/0006-obs-browser-software-osr-and-helper.patch) · **Shared**

Prepare software offscreen rendering and helper selection in the nested browser.

`browser-app.cpp`, `browser-client.cpp`, `obs-browser-plugin.cpp`

### [0007-fix-win-dshow-namespace-virtual-camera-queues-by-run](../patches/0007-fix-win-dshow-namespace-virtual-camera-queues-by-run.patch)

Namespace virtual camera producer and reader queues by runtime.

`plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.hpp`, `plugins/win-dshow/virtualcam.c`

### [0008-use-executable-path-for-libobs-data-with-private-cwd](../patches/0008-use-executable-path-for-libobs-data-with-private-cwd.patch)

Locate libobs data relative to the executable when the worker uses a private working directory.

`libobs/obs-windows.c`

### [0009-feat-libobs-add-frame-boundary-dual-lane-swaps](../patches/0009-feat-libobs-add-frame-boundary-dual-lane-swaps.patch)

Queue a two-view swap at a video boundary with a minimum frame and cancellation support.

`libobs/obs-internal.h`, `libobs/obs-video.c`, `libobs/obs-view.c`, `libobs/obs.c`, `libobs/obs.h`, `plugins/win-dshow/dshow-plugin.cpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.hpp`, `plugins/win-dshow/virtualcam-module/virtualcam-guid.h.in`, `plugins/win-dshow/virtualcam-module/virtualcam-module.cpp`, `plugins/win-dshow/virtualcam.c`

### [0010-fix-win-dshow-reject-ambiguous-queue-namespaces](../patches/0010-fix-win-dshow-reject-ambiguous-queue-namespaces.patch)

Refuse invalid or ambiguous DirectShow queue namespaces.

`plugins/win-dshow/directshow-namespace.h`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.hpp`, `plugins/win-dshow/virtualcam-module/virtualcam-module.cpp`, `plugins/win-dshow/virtualcam.c`

### [0011-feat-runtime-telemetry-producer](../patches/0011-feat-runtime-telemetry-producer.patch)

Correlate runtime stages and check metadata versions and bounds before reading return data.

`plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.hpp`, `plugins/win-dshow/virtualcam.c`, `shared/obs-shared-memory-queue/shared-memory-queue.c`, `shared/obs-shared-memory-queue/shared-memory-queue.h`

### [0012-feat-libobs-add-low-latency-output-interleaving](../patches/0012-feat-libobs-add-low-latency-output-interleaving.patch) · **Shared**

Allow low-latency packet interleaving on outputs that request it.

`libobs/obs-internal.h`, `libobs/obs-output.c`, `libobs/obs.h`

### [0013-perf-libobs-decouple-live-video-from-audio-watermark](../patches/0013-perf-libobs-decouple-live-video-from-audio-watermark.patch) · **Shared**

Advance live video independently of the audio watermark.

`libobs/obs-output.c`, `libobs/obs.h`

### [0014-perf-nvenc-drain-ULL-bitstreams-immediately](../patches/0014-perf-nvenc-drain-ULL-bitstreams-immediately.patch) · **Shared**

Limit buffered NVENC bitstreams under the ultra-low-latency tune.

`plugins/obs-nvenc/nvenc.c`

### [0015-perf-libobs-configurable-aux-view-cache](../patches/0015-perf-libobs-configurable-aux-view-cache.patch) · **Shared**

Let an auxiliary view choose its cache size.

`libobs/obs-internal.h`, `libobs/obs-view.c`, `libobs/obs.c`, `libobs/obs.h`

### [0016-feat-libobs-expose-video-pipeline-stage-telemetry](../patches/0016-feat-libobs-expose-video-pipeline-stage-telemetry.patch) · **Shared**

Expose stage timings for the video pipeline.

`libobs/obs-internal.h`, `libobs/obs-video.c`, `libobs/obs.c`, `libobs/obs.h`

### [0017-perf-libobs-pipeline-borrowed-preview-publication](../patches/0017-perf-libobs-pipeline-borrowed-preview-publication.patch)

Publish borrowed Preview frames through a registered callback.

`libobs/obs-internal.h`, `libobs/obs-output.c`, `libobs/obs-output.h`, `libobs/obs-video.c`, `libobs/obs.c`, `libobs/obs.h`, `plugins/win-dshow/virtualcam.c`

### [0018-feat-libobs-close-video-mix-stage-accounting](../patches/0018-feat-libobs-close-video-mix-stage-accounting.patch) · **Shared**

Account for additional stages of each video mix.

`libobs/obs-internal.h`, `libobs/obs-output.c`, `libobs/obs-video.c`, `libobs/obs.h`

### [0019-perf-win-dshow-pipeline-program-return-publication](../patches/0019-perf-win-dshow-pipeline-program-return-publication.patch)

Pipeline borrowed Program return frames.

`libobs/obs-video.c`, `plugins/win-dshow/virtualcam.c`

### [0020-perf-win-dshow-elide-unconsumed-preview-return-copies](../patches/0020-perf-win-dshow-elide-unconsumed-preview-return-copies.patch)

Skip Preview return copies when no consumer needs them.

`plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.hpp`, `plugins/win-dshow/virtualcam.c`

### [0021-perf-win-dshow-elide-unconsumed-program-return-copies](../patches/0021-perf-win-dshow-elide-unconsumed-program-return-copies.patch)

Skip Program return copies when no consumer needs them.

`plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.hpp`, `plugins/win-dshow/virtualcam.c`

### [0022-fix-cmake-qt-host-tool-argument-parsing](../patches/0022-fix-cmake-qt-host-tool-argument-parsing.patch)

Preserve Qt host-tool arguments during CMake configuration.

`cmake/windows/buildspec.cmake`

### [0022-perf-libobs-remove-initial-gpu-encode-frame-delay](../patches/0022-perf-libobs-remove-initial-gpu-encode-frame-delay.patch) · **Shared**

Remove the initial GPU encode scheduling delay.

`libobs/obs-internal.h`

### [0023-fix-win-dshow-atomic-return-queue](../patches/0023-fix-win-dshow-atomic-return-queue.patch)

Publish return data and metadata through atomic queue updates.

`plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.hpp`, `plugins/win-dshow/virtualcam.c`, `shared/obs-shared-memory-queue/shared-memory-queue.c`, `shared/obs-shared-memory-queue/shared-memory-queue.h`

### [0024-feat-win-dshow-d3d11-return-capability-skeleton](../patches/0024-feat-win-dshow-d3d11-return-capability-skeleton.patch)

Provide D3D11 return ring and mapping checks. The private helper in 0043 owns GPU access.

`plugins/win-dshow/CMakeLists.txt`, `plugins/win-dshow/virtualcam-module/CMakeLists.txt`, `plugins/win-dshow/virtualcam-module/d3d11-return-transport.cpp`, `plugins/win-dshow/virtualcam-module/d3d11-return-transport.hpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.hpp`, `plugins/win-dshow/virtualcam.c`, `shared/obs-shared-memory-queue/shared-memory-queue.c`

### [0025-fix-win-dshow-bootstrap-consumer-gated-return-format](../patches/0025-fix-win-dshow-bootstrap-consumer-gated-return-format.patch)

Offer a provisional NV12 format until consumer-gated publication supplies its first frame.

`plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`

### [0026-fix-libobs-pipeline-stats-atomic-snapshot](../patches/0026-fix-libobs-pipeline-stats-atomic-snapshot.patch) · **Shared**

Read pipeline statistics as a coherent snapshot.

`libobs/obs-internal.h`, `libobs/obs-output.c`, `libobs/obs-video.c`, `libobs/obs.c`

### [0027-perf-win-dshow-bulk-copy-tight-nv12](../patches/0027-perf-win-dshow-bulk-copy-tight-nv12.patch)

Copy tightly packed NV12 in bulk while preserving strided handling.

`shared/obs-shared-memory-queue/shared-memory-queue.c`

### [0028-feat-libobs-telemetry-output-enqueue-timestamp](../patches/0028-feat-libobs-telemetry-output-enqueue-timestamp.patch) · **Shared**

Record output enqueue time independently of delivery time.

`libobs/obs-encoder.h`, `libobs/obs-output.c`

### [0029-fix-win-dshow-lease-watcher](../patches/0029-fix-win-dshow-lease-watcher.patch)

Watch consumer leases outside the video callback.

`plugins/win-dshow/virtualcam.c`

### [0030-feat-libobs-interleaver-mutex-wait-telemetry](../patches/0030-feat-libobs-interleaver-mutex-wait-telemetry.patch) · **Shared**

Measure interleaver lock wait separately from queue residence.

`libobs/obs-encoder.h`, `libobs/obs-output.c`

### [0031-fix-replay-buffer-stop-without-timestamp](../patches/0031-fix-replay-buffer-stop-without-timestamp.patch) · **Shared**

Finish replay capture on a packet when a stop timestamp is missing.

`plugins/obs-ffmpeg/obs-ffmpeg-mux.c`

### [0032-fix-cpu-queue-mapping-collision](../patches/0032-fix-cpu-queue-mapping-collision.patch)

Refuse a collision on the win-dshow CPU queue mapping.

`plugins/win-dshow/shared-memory-queue.c`

### [0033-fix-consumer-lease-collision](../patches/0033-fix-consumer-lease-collision.patch)

Refuse an occupied consumer lease.

`plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`

### [0034-fix-d3d11-consumer-liveness](../patches/0034-fix-d3d11-consumer-liveness.patch)

Track the registered D3D11 consumer process lifetime.

`plugins/win-dshow/virtualcam-module/d3d11-return-transport.cpp`

### [0035-fix-modern-cpu-queue-mapping-collision](../patches/0035-fix-modern-cpu-queue-mapping-collision.patch)

Refuse a collision in the shared CPU queue implementation.

`shared/obs-shared-memory-queue/shared-memory-queue.c`

### [0036-fix-d3d11-producer-consumer-liveness](../patches/0036-fix-d3d11-producer-consumer-liveness.patch)

Retire D3D11 sessions if either endpoint dies.

`plugins/win-dshow/virtualcam-module/d3d11-return-transport.cpp`

### [0037-fix-d3d11-consumer-session-cleanup](../patches/0037-fix-d3d11-consumer-session-cleanup.patch)

Release consumer session state on failure and teardown.

`plugins/win-dshow/virtualcam-module/d3d11-return-transport.cpp`

### [0038-fix-d3d11-stale-registration-invalidation](../patches/0038-fix-d3d11-stale-registration-invalidation.patch)

Invalidate stale registrations before accepting replacements.

`plugins/win-dshow/virtualcam-module/d3d11-return-transport.cpp`

### [0039-fix-d3d11-invalidate-registration-before-session-loo](../patches/0039-fix-d3d11-invalidate-registration-before-session-loo.patch)

Clear a prior registration even if the new session lookup fails.

`plugins/win-dshow/virtualcam-module/d3d11-return-transport.cpp`

### [0040-fix-dshow-move-registration-to-producer-owned-pipe](../patches/0040-fix-dshow-move-registration-to-producer-owned-pipe.patch)

Validate consumer identity on a producer-owned pipe while retaining read-only CPU access.

`plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.hpp`, `plugins/win-dshow/virtualcam.c`, `shared/obs-shared-memory-queue/shared-memory-queue.c`, `shared/obs-shared-memory-queue/shared-memory-queue.h`

### [0041-fix-d3d11-producer-authoritative-readonly-abi-v2](../patches/0041-fix-d3d11-producer-authoritative-readonly-abi-v2.patch)

Keep D3D11 control state producer-owned and refuse incompatible ABI versions.

`plugins/win-dshow/virtualcam-module/d3d11-return-transport.cpp`, `plugins/win-dshow/virtualcam-module/d3d11-return-transport.hpp`, `plugins/win-dshow/virtualcam.c`

### [0042-feat-libobs-d3d11-direct-nt-shared-copy](../patches/0042-feat-libobs-d3d11-direct-nt-shared-copy.patch)

Copy directly to a validated NT-shared texture where supported.

`libobs-d3d11/d3d11-subsystem.cpp`, `libobs/graphics/device-exports.h`, `libobs/graphics/graphics-imports.c`, `libobs/graphics/graphics-internal.h`, `libobs/graphics/graphics.c`, `libobs/graphics/graphics.h`

### [0043-fix-d3d11-private-helper-authenticated-return](../patches/0043-fix-d3d11-private-helper-authenticated-return.patch)

Bind GPU access to a private helper. The producer publishes the CPU relay to external readers.

`plugins/win-dshow/CMakeLists.txt`, `plugins/win-dshow/virtualcam-module/CMakeLists.txt`, `plugins/win-dshow/virtualcam-module/d3d11-return-auth.c`, `plugins/win-dshow/virtualcam-module/d3d11-return-auth.h`, `plugins/win-dshow/virtualcam-module/d3d11-return-transport.cpp`, `plugins/win-dshow/virtualcam-module/d3d11-return-transport.hpp`, `plugins/win-dshow/virtualcam-module/pulsar-d3d11-return-helper.cpp`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `plugins/win-dshow/virtualcam.c`

### [0044-fix-dshow-trace-sidecar](../patches/0044-fix-dshow-trace-sidecar.patch)

Write DirectShow observations to a separate trace file.

`plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`

### [0045-perf-libobs-preserve-hot-lane-activation](../patches/0045-perf-libobs-preserve-hot-lane-activation.patch) · **Shared**

Preserve hot producers when views exchange roles.

`libobs/obs-internal.h`, `libobs/obs-source.c`, `libobs/obs-view.c`, `libobs/obs.h`

### [0046-fix-win-dshow-propagate-runtime-namespace-through-Ch](../patches/0046-fix-win-dshow-propagate-runtime-namespace-through-Ch.patch)

Resolve the runtime namespace from the Chromium switch when the child lacks the environment.

`plugins/win-dshow/directshow-namespace.h`, `plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `plugins/win-dshow/virtualcam.c`

### [0046-perf-libobs-preserve-equal-view-activation](../patches/0046-perf-libobs-preserve-equal-view-activation.patch) · **Shared**

Keep shared sources active on equal-view swaps.

`libobs/obs-view.c`

### [0047-fix-dshow-retain-equal-clock-stage-observations](../patches/0047-fix-dshow-retain-equal-clock-stage-observations.patch)

Keep stage observations with equal clock readings.

`plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`

### [0048-perf-dshow-evaluate-fresh-frame-polling](../patches/0048-perf-dshow-evaluate-fresh-frame-polling.patch)

Offer bounded polling for fresh Program return frames.

`plugins/win-dshow/virtualcam-module/virtualcam-filter.cpp`, `shared/obs-shared-memory-queue/shared-memory-queue.c`, `shared/obs-shared-memory-queue/shared-memory-queue.h`

### [0049-fix-telemetry-encode-content-time](../patches/0049-fix-telemetry-encode-content-time.patch) · **Shared**

Track encoded content time separately from encoder cadence.

`libobs/obs-encoder.c`, `libobs/obs-encoder.h`, `libobs/obs-internal.h`, `libobs/obs-video-gpu-encode.c`, `libobs/obs-video.c`

### [0050-perf-libobs-current-readback-content-identity](../patches/0050-perf-libobs-current-readback-content-identity.patch)

Carry content identity through CPU readback, video I/O, encoding and return publication.

`libobs/media-io/video-io.c`, `libobs/media-io/video-io.h`, `libobs/obs-encoder.c`, `libobs/obs-encoder.h`, `libobs/obs-video.c`, `plugins/win-dshow/virtualcam.c`

### [0051-perf-nvenc-drain-ready-batches](../patches/0051-perf-nvenc-drain-ready-batches.patch) · **Shared**

Drain batches of ready NVENC packets when explicitly enabled.

`libobs/obs-encoder.c`, `libobs/obs-encoder.h`, `libobs/obs-internal.h`, `libobs/obs-video-gpu-encode.c`, `plugins/obs-nvenc/nvenc-internal.h`, `plugins/obs-nvenc/nvenc.c`

### [0052-perf-nvenc-service-asynchronous-output](../patches/0052-perf-nvenc-service-asynchronous-output.patch)

Use Windows completion events for optional NVENC output servicing.

`libobs/obs-encoder.h`, `libobs/obs-video-gpu-encode.c`, `libobs/util/threading-windows.c`, `libobs/util/threading.h`, `plugins/obs-nvenc/nvenc-d3d11.c`, `plugins/obs-nvenc/nvenc-internal.h`, `plugins/obs-nvenc/nvenc.c`

### [0053-fix-libobs-current-readback-audio-alignment](../patches/0053-fix-libobs-current-readback-audio-alignment.patch) · **Shared**

Align current-surface presentation time with audio while retaining content time.

`libobs/obs-video.c`

### [0054-fix-libobs-gpu-error-stop-lifecycle](../patches/0054-fix-libobs-gpu-error-stop-lifecycle.patch) · **Shared**

Retire a failed GPU encoder outside its encode thread.

`libobs/obs-encoder.c`, `libobs/obs-internal.h`

### [0055-perf-libobs-default-qualified-current-readback](../patches/0055-perf-libobs-default-qualified-current-readback.patch) · **Shared**

Select CPU readback automatically for the Windows NV12 configuration described above.

`libobs/obs-video.c`

### [0056-fix-libobs-auto-readback-hardware-gate](../patches/0056-fix-libobs-auto-readback-hardware-gate.patch) · **Shared**

Require a hardware adapter for automatic current-surface readback.

`libobs/obs-video.c`

### [0057-feat-source-core-memory-readback](../patches/0057-feat-source-core-memory-readback.patch) · **Shared**

Expose a Windows lower bound on libobs source memory for GetSourceStats.

`libobs/obs-source.c`, `libobs/obs.h`

### [0058-fix-build-provision-cef-for-full-pulsar](../patches/0058-fix-build-provision-cef-for-full-pulsar.patch) · **Shared**

Provision the pinned CEF dependency for full builds independently of the upstream browser target.

`cmake/common/buildspec_common.cmake`

### [0059-fix-source-telemetry-profiling-lease](../patches/0059-fix-source-telemetry-profiling-lease.patch) · **Shared**

Lease source profiling for five seconds per read independently of explicit resource tracing.

`libobs/util/source-profiler.c`, `libobs/util/source-profiler.h`

### [0060-fix-nvidia-effect-initialization-and-logging](../patches/0060-fix-nvidia-effect-initialization-and-logging.patch)

Bind images before loading NVIDIA blur and handle empty SDK log messages.

`plugins/nv-filters/nvidia-audiofx-filter.c`, `plugins/nv-filters/nvidia-videofx-filter.c`

### [0061-fix-nvidia-audio-zero-intensity-bypass](../patches/0061-fix-nvidia-audio-zero-intensity-bypass.patch)

Pass original PCM through the existing FIFO at zero intensity, including VAD bypass.

`plugins/nv-filters/nvidia-audiofx-filter.c`

### [0062-fix-nvidia-audio-settings-worker](../patches/0062-fix-nvidia-audio-settings-worker.patch)

Recreate AFX handles on a worker when method, intensity or VAD changes. Pass PCM during loading.

`plugins/nv-filters/nvidia-audiofx-filter.c`

### [0063-add-nvidia-video-denoise-and-comparison](../patches/0063-add-nvidia-video-denoise-and-comparison.patch)

Gate video denoising on installed VFX models. Split comparison also appears in Program.

`plugins/nv-filters/data/rtx_blur.effect`, `plugins/nv-filters/data/rtx_greenscreen.effect`, `plugins/nv-filters/nv-filters.c`, `plugins/nv-filters/nvidia-videofx-filter.c`

### [0064-add-nvidia-ar-effects-and-demand-processing](../patches/0064-add-nvidia-ar-effects-and-demand-processing.patch)

Register Auto Frame and Eye Contact with the AR SDK and defer model allocation until rendering.

`plugins/nv-filters/data/rtx_blur.effect`, `plugins/nv-filters/nv-filters.c`, `plugins/nv-filters/nvidia-videofx-filter.c`

### [0065-perf-d3d11-opt-in-program-present-queue](../patches/0065-perf-d3d11-opt-in-program-present-queue.patch)

Allow the Program window to request a swap-chain queue budget and bounded DXGI trace.

`libobs-d3d11/CMakeLists.txt`, `libobs-d3d11/d3d11-rebuild.cpp`, `libobs-d3d11/d3d11-subsystem.cpp`, `libobs-d3d11/d3d11-subsystem.hpp`, `libobs-d3d11/pulsar-program-present.hpp`

### [0066-feat-libobs-encoder-request-keyframe](../patches/0066-feat-libobs-encoder-request-keyframe.patch)

Expose an optional keyframe request for initialized x264 and NVENC encoders.

`libobs/obs-encoder.c`, `libobs/obs-encoder.h`, `libobs/obs.h`, `plugins/obs-nvenc/nvenc-internal.h`, `plugins/obs-nvenc/nvenc.c`, `plugins/obs-x264/obs-x264.c`

### [0067-fix-obs-qsv11-roi-cap-v1](../patches/0067-fix-obs-qsv11-roi-cap-v1.patch)

Advertise region-of-interest support on QSV v1 texture and copy entries.

`plugins/obs-qsv11/obs-qsv11.c`

## Linux files

These variants and extracts are interleaved with the shared files by the
Linux build script. Use only one variant of each encoder patch.

### [0009-libobs](../patches-linux/0009-libobs.patch)

Extract the view swap, cancellation and main-view access without DirectShow.

`libobs/obs-internal.h`, `libobs/obs-video.c`, `libobs/obs-view.c`, `libobs/obs.c`, `libobs/obs.h`

### [0017-libobs](../patches-linux/0017-libobs.patch)

Extract borrowed video callback registration and removal.

`libobs/obs-internal.h`, `libobs/obs-output.c`, `libobs/obs-output.h`, `libobs/obs-video.c`, `libobs/obs.c`, `libobs/obs.h`

### [0019-libobs](../patches-linux/0019-libobs.patch)

Extract pipelined readback in libobs.

`libobs/obs-video.c`

### [0050-libobs](../patches-linux/0050-libobs.patch)

Extract content timestamps for video I/O and encoding.

`libobs/media-io/video-io.c`, `libobs/media-io/video-io.h`, `libobs/obs-encoder.c`, `libobs/obs-encoder.h`, `libobs/obs-video.c`

### [0056-linux-unused-var-fixup](../patches-linux/0056-linux-unused-var-fixup.patch)

Guard variables used only by the Windows adapter check.

`libobs/obs-video.c`

### [0066-feat-libobs-encoder-request-keyframe](../patches-linux/0066-feat-libobs-encoder-request-keyframe.patch)

Supply the Linux keyframe callback for initialized x264 and NVENC encoders.

`libobs/obs-encoder.c`, `libobs/obs-encoder.h`, `libobs/obs.h`, `plugins/obs-nvenc/nvenc-internal.h`, `plugins/obs-nvenc/nvenc.c`, `plugins/obs-x264/obs-x264.c`

### [0067-fix-obs-qsv11-roi-cap-v1](../patches-linux/0067-fix-obs-qsv11-roi-cap-v1.patch)

Declare QSV v1 region support on texture and copy entries.

`plugins/obs-qsv11/obs-qsv11.c`

### [0068-linux-opengl-program-present-diagnostics](../patches-linux/0068-linux-opengl-program-present-diagnostics.patch)

Expose EGL presentation counters and a selectable swap interval.

`libobs-opengl/CMakeLists.txt`, `libobs-opengl/gl-nix.c`, `libobs-opengl/gl-wayland-egl.c`, `libobs-opengl/gl-x11-egl.c`, `libobs-opengl/pulsar-program-present-linux.h`

### [0069-linux-shared-memory-queue-posix](../patches-linux/0069-linux-shared-memory-queue-posix.patch)

Use POSIX shared memory with read-only consumers, exclusive writers and orphan recovery.

`shared/obs-shared-memory-queue/shared-memory-queue.c`, `shared/obs-shared-memory-queue/shared-memory-queue.h`

### [0070-linux-ffmpeg-vaapi-roi](../patches-linux/0070-linux-ffmpeg-vaapi-roi.patch)

Supply FFmpeg region side data for VAAPI H.264 and HEVC.

`plugins/obs-ffmpeg/obs-ffmpeg-vaapi.c`

### [0071-linux-audio-render-lock-decoupling](../patches-linux/0071-linux-audio-render-lock-decoupling.patch)

Snapshot mix and source references under lock so rendering can proceed without blocking audio enumeration on the same locks.

`libobs/obs-internal.h`, `libobs/obs-scene.c`, `libobs/obs-video.c`, `libobs/obs-view.c`, `libobs/obs.c`
