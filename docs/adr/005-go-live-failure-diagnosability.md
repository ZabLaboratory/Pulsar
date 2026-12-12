# ADR 005 — Diagnosing a go-live failure

Accepted on 2026-08-10 by @ClodoCapeo. Author Atlas. This English digest
includes the two R10 amendments. The linked historical record preserves
the exact RC1–RC24 tests and approval text.

## Decision and ordering

An aborted incident exposed two gaps. The default libobs handler split
messages across streams with little context. Consumers inferred startup
from text that could include credentials. Establish the data boundary
before enabling a durable file sink or replacing a consumer's parser.

1. **3.0–3.2** Disable unsafe payload dumps by default. Install a process-wide
   handler early, retain severity, timestamp, subsystem and session, and
   redact known credential values and sensitive forms before forwarding,
   buffering or writing. Protect the directory and files for the running
   account. Retain stderr and report a failed sink without taking the
   show down. Enforce file count, total size and age limits together.
2. **3.3** Preserve stdout compatibility. Emit `PULSAR_SESSION <id>` before
   the existing ready sentinel on its own line. Accept `PULSAR_SESSION_ID`
   or derive an ID. Join the two processes by ID, keeping their logs separate.
3. **3.4–3.5** Use the [closed failure classification](../runbooks/diagnose-a-failed-go-live.md).
   Each attempt settles once per destination, including successful starts.
   `OutputAttemptSettled` owns the startup verdict. `OutputFailed` reports
   an unexpected stop after activation. Requested stops and unrelated
   optional filter warnings must never initiate retries. Preserve `unknown`.
4. **3.6** `GetDiagnostics` reports counters and state. Bound recent warnings
   and errors in memory. Refuse log paths and lines explicitly for a wider
   bind. Accept no arbitrary path. `StopLogFileWrite` records the stop,
   closes the current file idempotently and cannot reopen it in-process.
5. **3.7–3.10** Migrate host retry logic to typed events after the runtime
   exposes them. Check version skew, maintain boot probes and document
   collection, redaction, escalation and rollback in the runbook.

## Risks, acceptance and rollback

Exercise the handler across all severities and stdout consumers. Test rejected
credentials, failed starts, active disconnects, deliberate stops, optional
filter warnings and independent destinations. Verify session correlation,
redaction of keys and passwords, restrictive permissions, rotation at each
bound, an unwritable directory, non-loopback refusals and file shutdown during
publication. A stream key may persist beyond the process. Rotation interrupts
publication and requires an explicit operator decision. Disable future file
writes with `PULSAR_LOG_FILE=off`. Keep protection and redaction in place.

## Amendment 2 supersedes Amendment 1's R10 location

The deployment precondition applies to the **parent** containing
`obs-websocket/`. It must remain private to the deployment account. Ownership
checks on the child and published configuration do not cover every later
path lookup. Reject unexpected owners and reparse points, protect temporary
files and verify the final owner. Moving outside per-user deployment requires
the explicit review specified by A1.RC2. The historical review distinguished
implementation from an exercised probe. A skipped junction test cannot count
as proof. Consult A2.1–A2.4 in the original for precise conditions.

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/adr/005-go-live-failure-diagnosability.md)
