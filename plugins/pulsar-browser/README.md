# Render a browser source

This module registers `browser_source` and stages the `pulsar-browser-page`
helper. The [build definition](CMakeLists.txt) owns the CEF runtime layout.
The nested [OBS browser patch](../../patches/README.md) applies to a
separate checkout. Keep a single browser loader in the deployed runtime.

## Get a page on screen

1. Choose the full Windows package or a [Linux build](../../docs/linux-port/INSTALL.md)
   with CEF enabled. Keep the module, helper, libraries, locales and
   resources together. On Windows the helper lives under `obs-plugins/64bit/`.
2. Check `GetInputKindList` for `browser_source`. Use a trusted page.
   [CEF startup](browser-app.cpp) sets `--no-sandbox`. The managed
   [replacement helper](../pulsar-scene-source/README.md) sets
   `webpage_control_level` to zero. This restricts page control of OBS
   and leaves the content trust decision with the host.
3. For a composed scene, create or update the intended browser input through
   the [host API](../../docs/PROTOCOL.md). Check URL, source dimensions,
   frame rate, visibility and page audio settings. Follow the
   [capture guide](../../docs/architecture/capture-paths.md) for staging.
4. Trigger a visible change and compare the source, Preview, committed
   Program and recorded picture. A loaded module can still produce stale
   or blank content. Check the helper and resources before diagnosing a
   rendering failure.

When registered, the `obs-browser` vendor's `emit_event` request passes
`event_name` and optional `event_data` to browser content. Keep sensitive
information out of page events.

## Inspect the rendering path

[Browser callbacks](browser-client.cpp) handle software paints and accelerated
frames. On supported Windows hardware the accelerated path uses D3D11
texture sharing. Qualify accelerated and software rendering separately.
The [Linux browser probe](../../scripts/probe-browser-linux.py) checks a
different platform from the Windows D3D11 path.

The optional Vision reserve is local to one source. Set
`vision_ready_texture_queue` to true on that source to request it.
The default is false. `vision_capture_fps` accepts 30–360 and defaults
to 288. This sets a capture ceiling independent of the OBS output rate.
Check actual publication and output rates before drawing conclusions.

- The [D3D11 queue](ready-texture-queue.hpp) copies a borrowed CEF texture
  during the paint callback and checks GPU completion before publication.
  Eight pending textures and one displayed texture share a 128 MiB limit.
  Unsupported formats and allocation or query failures can trigger fallback.
- The [ordering policy](ready-texture-order.hpp) publishes in arrival order
  at most once per OBS video tick. Priming needs four ready captures or a
  ready head after 250 ms. A full queue rejects the arriving capture.
- [Source feedback](obs-browser-source.cpp) sends `visionTextureQueue`
  events to the page at most 20 times per second. Inspect `event.detail`
  with schema `pulsar.vision-texture-queue.v1`. Native consumers can query
  `vision_texture_queue_stats`. Compare `sourceGeneration`, `active`,
  `queued` and `pending` before interpreting cumulative counts.
- Track `full`, `abandoned`, `failures` and `repeated`. Compare
  `arrivalNs`, `readyObservedNs` and `publicationNs` for the published
  `captureOrdinal`. Different callbacks can contain identical pixels.
  Verify distinct images and display timing independently.

## Release a browser safely

[Posted tasks](browser-source-task-state.hpp) can outlive the OBS callback
that scheduled them. The [render](browser-render-callback-gate.hpp) and
[audio](browser-audio-callback-gate.hpp) gates coordinate callbacks with
destruction. [Module shutdown](obs-browser-plugin.cpp) observes browser
close completion before the worker releases frontend and libobs resources.
A failed barrier requires investigation before reusing a runtime.

Use the [queue test](tests/ready-texture-order.cpp) for CPU scheduling,
the [shutdown probe](../../scripts/probe-cef-shutdown.py) for lifecycle
and the [capture package](../../packages/capture-pgm-compat/README.md)
for recorded output. Keep the [browser license](COPYING) with redistributed
sources and follow the [distribution guide](../../docs/DISTRIBUTION.md).
