# Diagnose a failed go-live

Applies to the legacy stream, individual destinations and the virtual camera.
See the [vendor protocol](../PROTOCOL.md) and [ADR 005](../adr/005-go-live-failure-diagnosability.md).

## Preserve the session

Copy relevant files to an approved private incident directory before wrapper
shutdown or rotation. Default limits apply together at ten files, 16 MiB and
seven days. Resolve `PULSAR_LOG_DIR` first, then `<PULSAR_RUNTIME_DIR>/logs`,
then `%LOCALAPPDATA%\Pulsar\logs` for legacy Windows deployments. Check
`GetDiagnostics.log_path` when the child is alive. Review redacted extracts
before sharing. Keep raw stdout private.

If boot stops before `PULSAR_READY`, check ownership diagnostics on stderr.
A foreign-owned `obs-websocket` directory causes a deliberate refusal.
Provision a fresh private runtime under a trusted parent and check permissions
before restarting. The Node wrappers also wait for the libobs readiness
message and establish an authenticated connection.

## Identify the failure

Join the host and engine logs using `PULSAR_SESSION <id>` and the vendor
`session` field. Find `pulsar:OutputAttemptSettled` for this destination and
attempt. A `live` verdict means startup succeeded. A `failed` verdict carries
the startup classification. If missing, verify subscriptions, connection
history and current state before retrying.

After a successful start, use `pulsar:OutputFailed` for an unexpected active
stop. A requested stop or graceful drain is normal. An optional filter failure
can generate a warning while publication continues.

| `reason_class` | Next action |
|---|---|
| `auth_rejected` | Verify destination identity and credentials privately. Correct an invalid key. Treat suspected exposure as a separate incident. |
| `ingest_unreachable` | Check DNS, routes, port and service health before a new start. |
| `ingest_dropped` | Inspect link stability and `last_error` after an established connection. Compare destinations. |
| `encoder_failed` | Compare boot-time encoder selection, `GetVideoSettings`, `GetCapabilities` and device availability. |
| `config_rejected` | Correct destination kind, URL or key before trying the network. |
| `disconnected_local` | Check the local process, virtual camera and competing stop requests. |
| `unknown` | Preserve the code and reviewed error text. Escalate without guessing. |

## Collect evidence

Call `GetDiagnostics` for output state, counters by severity and the bounded
in-memory warning/error tail. A non-loopback bind returns an explicit refusal
for sensitive fields. Match the session, output, destination, attempt,
`OBS_OUTPUT_*` code and timestamps. Keep host and engine files separate.

`StopLogFileWrite` closes the active file sink until restart. Set
`PULSAR_LOG_FILE=off` for subsequent boots if required. Rotating a publishing
key interrupts the stream. The operator must make that decision explicitly,
never as an automatic response to a reason class. WebSocket passwords
have a separate, per-session lifetime.
