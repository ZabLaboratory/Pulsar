# Operate a live session

Keep a working fallback available throughout the show. Define who may switch to it. Run the preflight with the actual installation, operator account and destination configuration.

## Before the show

1. **Identify the build.** Verify the [archive](DISTRIBUTION.md), executable version and matching client. Reserve space for recordings, logs and journals. Give each child a private writable directory outside the binary tree.
2. **Connect.** Drain process output, wait for readiness and authenticate on loopback. Subscribe before issuing commands. Call `GetVersion` and `GetVideoSettings`. Use the `pulsar` vendor for `GetCapabilities` and `pulsar-scene-switch` for `GetState`. Confirm the selected GPU, encoder, resolution, rate and source kinds.
3. **Prove the picture.** Frame both lanes, check moving content and inspect the actual browser overlay if used. Prepare a different shot. Verify that only Preview changes. Execute a Take and compare the reported frame and role map with recorded pixels.
4. **Listen.** Verify the [common Program route](contracts/program-audio.md) and each expected track. Monitor the return. Check left and right channels and A/V sync through a switch.
5. **Observe output.** Record locally and decode the file. For a network rehearsal use an approved test receiver. Match its first and last observed frames to the planned window. Verify each destination independently.
6. **Exercise recovery.** Reconnect the host, stop and restart a disposable receiver and demonstrate rollback away from air. Measure the recovery time and note who retained control. Use [the qualification checklist](QUALIFICATION.md) to decide whether to proceed.

## When the picture does not change

Compare `runtime_instance_id`, intent, command, revisions and `server_seq` with [the switch contract](architecture/switch-authority.md). Preparation, acceptance and media commit are separate observations. A lost event calls for state reconciliation. Avoid sending a new Take until the result is known.

| Symptom | First check | Response |
| --- | --- | --- |
| No listener or connection refused | Child exit status, runtime directory ownership and the earliest module error | Correct the missing resource or start in a fresh private directory. Use the child's reported port. |
| Browser input missing or blank | Full package, `browser_source` registration, CEF resources, page and capture size | Try a local animated page. Compare a [healthy, black and frozen capture](../packages/capture-pgm-compat/README.md) before blaming transport. |
| Unexpected encoder or high latency | Effective encoder, fallback, GPU load, frame age and queue depth | Preserve counters and switch to the rehearsed profile. Reproduce the load away from air. |
| NVIDIA effects missing | Full package, `nv_filters` capability, SDK usability and models | Bypass the affected filter and verify the image. Keep driver and SDK files outside the bundle. Restore a complete qualified installation if required. |
| Return is black or stale | Selected session, return role, lease and frame identity | Reattach the correct reader. Compare the CPU path on a fresh process. |
| Recording still flushing | Stop response, event and `GetRecordStatus` | Follow [recording finalization](#stop-and-preserve-the-recording) before shutdown. |

## Network output fails

Correlate the runtime session, destination and attempt. `OutputAttemptSettled` reports startup. `OutputFailed` reports an unexpected loss after activation. Read back the live output, counters and receiver state before retrying. An enabled destination can be inactive.

| Reason | Next check |
| --- | --- |
| `config_rejected` or `auth_rejected` | Check the destination kind, URL and credentials in private. |
| `ingest_unreachable` | Check the endpoint, name resolution and connectivity. |
| `ingest_dropped` | Compare independent receivers, backlog and the time of the last received packet. |
| `encoder_failed` | Check the boot selection and current device capabilities. Try a previously verified profile off air. |
| `disconnected_local` | Check the local process, virtual camera and competing stop requests. |
| `unknown` | Retain the code and sanitized error text. Escalate with the exact operation and observation times. |

For a mirrored path, check [Theseus](../trinity/theseus/README.md) readiness and receiver continuity. A healthy local socket cannot establish that the venue accepted the feed.

## DirectShow return

ProgramReturn and PreviewReturn deliver system-memory NV12 to readers. A watcher polls the consumer lease every 20 ms plus scheduling delay. It closes the event handle after probing and also requires a live registration. The video callback reads the atomic activity flag. A detached consumer must stop publication and a reconnect must re-establish identity. Enable `PULSAR_DIRECTSHOW_LEASE_TELEMETRY=1` before launch to inspect polls, hits, misses, expiry and fallback on shutdown.

The default CPU queue has a read-only consumer view. `PULSAR_RETURN_TRANSPORT=d3d11` selects an optional private helper path for 1920 × 1080 NV12. The helper performs readback and publishes to the CPU mapping. Check the actual selection and fallback reason, adapter, epoch, sequence and frame age. A functioning CPU fallback does not verify GPU transport. Use `PULSAR_RETURN_TRANSPORT=cpu` on a fresh process for comparison. Keep `PULSAR_DIRECTSHOW_TRACE_PATH` separate from the producer trace.

## Stop and preserve the recording

Subscribe before `StopRecord`. Retain the returned `outputPath`. If a 702 response explicitly says the stop is pending, wait for `RecordStateChanged` to report `STOPPED` and confirm that the recorder is inactive. Do not send a duplicate stop. Investigate other errors separately.

Stop network destinations and verify their final state. Save required media and journals outside the temporary runtime directory. Obtain `GetDiagnostics` before shutdown and keep reviewed excerpts only. Raw process output can contain credentials. Let the launcher reap its own child. Decode the recording and verify the [journal](../trinity/continuum/README.md) before using either for recovery.
