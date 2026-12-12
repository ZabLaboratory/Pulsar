# WebSocket control and events

This module implements the authenticated v5 control channel. The Windows
artifact is `obs-websocket.dll`. [Headless](../pulsar-headless/README.md)
seeds a private configuration before loading the module. The
[server](src/websocketserver/WebSocketServer.cpp) defaults to loopback.
`PULSAR_WS_BIND` can override the address. Keep credentials and raw worker
output private.

## Find a request

1. Complete the Hello, Identify and Identified exchange with the v5
   password challenge. Check `GetVersion` and required registrations on
   the current worker. Follow the [protocol guide](../../docs/PROTOCOL.md)
   for envelopes, authentication and event subscriptions.
2. For a baseline request, start with the
   [handler table](src/requesthandler/RequestHandler.cpp). The
   [frontend](../pulsar-frontend-stub/README.md) supplies scene and output
   state without the OBS Studio user interface.
3. For a vendor operation, use `CallVendorRequest` with `vendorName`,
   `requestType` and `requestData`. Inspect the nested result for a refusal.
   Decode `VendorEvent` against the [registered owner](../README.md).
   A WebSocket request ID and a scene-switch command ID have different
   lifetimes. Reconcile switch revisions after reconnecting.
4. Drain outstanding requests before shutdown. [Module lifecycle](src/obs-websocket.cpp)
   coordinates listener readiness and callback quiescence with the worker.

## Interpret an output response

[Output verification](src/utils/Obs_OutputHelper.cpp) polls effective
state. `PULSAR_OUTPUT_VERIFY_MS` defaults to 250 ms and accepts 0–2,000 ms.
Recording stop uses a separate 2,000 ms window. A pending
[StopRecord](src/requesthandler/RequestHandler_Record.cpp) returns
`RequestProcessingFailed` (702) without a path. Recheck recording status
and the final file before retrying.

Watch `OutputAttemptSettled` and later `OutputFailed` events as applicable.
Use [failure classification](../pulsar-output-classify/README.md) and
[operations](../../docs/OPERATIONS.md) to diagnose start and runtime
failures. A local start cannot establish remote playback.

## Inspect a source

[Source handlers](src/requesthandler/RequestHandler_Sources.cpp) accept
`sourceName` or `sourceUuid` for `GetSourceStats`. A valid read renews a
five-second profiling lease. An inactive source can have `available` false
and null samples. Explicit resource tracing has its own policy.

- Compare CPU tick, first render and GPU render costs with the frame budget.
  `cpuTickMaxMs`, `cpuRenderFirstPassMaxMs` and `gpuRenderFirstPassMaxMs`
  are individual maxima. Summing them can mix different frames.
- Windows `ramBytes` covers core-owned allocations only. It excludes
  plugin, decoder, driver and GPU memory. Other platforms return null.
- `SOURCE_TELEMETRY_REQUIRES_UPDATED_LIBOBS` indicates an incompatible
  native dependency. Restore a matching runtime. The
  [bundle check](../../scripts/check-source-telemetry-bundle.py) inspects
  exports and imports.
- Check video dimensions before requesting a screenshot. Zero-size sources
  can fail before allocation. A valid source screenshot establishes only
  that source's picture.

Use the [output](../../scripts/probe-output-effect.py),
[telemetry](../../scripts/probe-source-telemetry.py) and
[screenshot](../../scripts/probe-source-screenshot.py) probes on an
isolated worker.
