# Worker bootstrap and shutdown

[main.cpp](main.cpp) owns the process that runs libobs. It creates a minimal
Qt application and installs the [frontend](../pulsar-frontend-stub/README.md)
before loading modules. Windows builds emit `pulsar.exe` and Linux builds
emit `pulsar`. Hosts communicate through the [WebSocket module](../pulsar-websocket/README.md).

## Start and identify a worker

Give concurrent workers different `PULSAR_RUNTIME_INSTANCE_ID` and
`PULSAR_RUNTIME_DIR` values. [Runtime identity](runtime-identity.cpp) and
[directory validation](dir-hardening.cpp) protect the instance and its
physical directory. If startup reports `PULSAR_RUNTIME_COLLISION`, identify
the live owner before changing anything. Renaming a path can still point
to the same directory.

On Windows the [real-time work queue](realtime-work-queue.cpp) acquires a
process reference with `RtwqStartup` before libobs can create WASAPI sources.
Check this stage first if audio initialization fails.

The worker seeds private WebSocket settings and checks `obs-outputs`,
`obs-ffmpeg`, `obs-x264` and `rtmp-services`. A missing required module
produces `critical_module_missing` before readiness. For
`websocket_not_ready`, inspect listener settings and the module load log.
Then check the frontend's actual sources and encoders.

| Startup signal | Handling |
|---|---|
| `PULSAR_SESSION` | Correlate logs with this worker. |
| `PULSAR_READY` | Contains the listener URL and password. Never publish raw stdout. |
| `ready, idling` | The Windows launchers use this marker before reading private connection settings. |

Use the [embedding lifecycle](../../docs/PRISM-EMBEDDING.md) and redacted
logging callbacks. The [log handler](log-handler.cpp) cannot sanitize a
host's independent raw pipe capture. Verify authentication, capabilities and
media separately.

## Stop and verify

1. Stop active outputs and wait for media finalization. Signal the worker
   through the host's graceful shutdown path. Windows also accepts a
   validated inherited event through `PULSAR_SHUTDOWN_EVENT_HANDLE`.
2. Wait for WebSocket quiescence, then the browser barrier when required.
   The frontend releases its sources before `obs_shutdown`. On Windows,
   `RtwqShutdown` releases this worker's reference after libobs teardown.
3. Treat `websocket_pre_shutdown_failed`, `browser_pre_shutdown_failed`
   and `frontend_source_cleanup_failed` as failed shutdowns. The worker
   avoids continuing into unsafe teardown when a barrier fails.

[Shutdown tests](../../tests/pulsar-headless-shutdown/) exercise worker exit.
The [WASAPI probe](../../tests/rtwq-lifecycle/probe-wasapi.py) needs Windows
and an actual audio endpoint. A startup check alone cannot establish
repeated device creation and release.
