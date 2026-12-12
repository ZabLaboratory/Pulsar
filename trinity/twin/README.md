# Pulsar Twin

`pulsar-twin` runs two deterministic engines on one host. It accepts
one packet at a time, sends it to both engines concurrently and compares their
complete replies byte for byte before publishing the selected reply. A worker
must confine its effects to its private journal, pipe and designated Studio
scratch area. Both admitted workers execute every live request.

The supervisor uses one persistent exchange loop for each pipe. The host
loop joins the peer before reusing a request or restarting a worker. With
`--prime` on Windows, both loops use the scoped MMCSS Playback registration
in `internal/playback`, shared with Studio. The two workers still receive
one common deadline. A missed response cannot grant extra time to its peer.

## Run

Build from the Trinity directory with Go 1.24 or newer. The example uses an
existing parent directory and a new journal directory. The caller must open
binary pipes and continuously drain both output streams. For an interactive
rehearsal, use [Studio](../studio/README.md#rehearse-a-show). Twin expects
framed bytes on stdin and writes the selected reply to its caller.
[Theseus](../theseus/README.md) handles downstream RTMP publication.

```powershell
go build -mod=readonly -trimpath -buildvcs=false -o ..\build\native\pulsar-twin.exe ./twin
..\build\native\pulsar-twin.exe --worker C:\show\pulsar-cell.exe --work-dir C:\show\run-001 --timeout-ms 3000 --switch-at 50
```

Each stdin request and stdout reply has a four-byte unsigned little-endian
payload size followed by exactly that many opaque bytes, at most 128 MiB.
The engine defines which payloads it accepts. The default has no handshake.
With `--prime` both cells must echo the framed PRIME5 probe within a
shared timeout. Twin then emits a single framed PRIME5 on stdout. The
probe never enters the journal, switch schedule or replay window.
Close stdin at a packet boundary to end the show. Wait for the process to
exit and check the publication count in the final diagnostic.

Twin starts slot 0 as primary. Each engine receives `--journal` and an
absolute path ending in `worker-<slot>-<generation>.journal`. The caller
owns the parent directory's access controls, disk space and journal retention.
Worker stderr is discarded. Twin emits newline-delimited JSON on stderr.
`worker_started` includes the slot, generation and PID. It confirms process
creation. The first matching response establishes live agreement.

- `--switch-at` selects a zero-based frame for changing the primary **before**
  publishing that frame. Omit the flag or use -1 for no planned change.
  `switched` reports the new slot and reason. A missing standby produces
  `switch_skipped` for a planned change.
- `--timeout-ms` defaults to 3000 and accepts 1 through 600000. Each pair of
  requests shares one exchange deadline. A replacement gets one deadline for
  the whole catch-up. Orderly shutdown allows this time per engine. These
  limits cover child I/O. They cannot bound process creation, host scheduling,
  waiting for input, or backpressure from the caller.
- `--replay-mib` defaults to 256 and accepts 0 through 4096. Zero disables
  catch-up. The budget counts retained input and output packets including
  both length prefixes. Live buffers, metadata, runtime memory and journals
  are separate. At most 65,536 pairs can be cached.
- `--checkpoint-window N` is an opt-in for `pulsar-cell` and accepts 0 through
  65,536. Leave it at zero for general deterministic engines. Use a positive
  value only for self-contained frames with a full route and all sources
  present at restart. Choose enough frames to rebuild the cell's source state.

### Closed journal mode

`--restore FILE` passes an absolute path to both cells. Keep this complete,
closed source journal unchanged for the entire run. On a replacement, Twin
passes the same journal and replays from zero only when all published input
is still cached. A sliding checkpoint cannot establish the previous routing
and media history of a closed show. If the prefix is gone, Twin emits
`degraded` with `prefix_unavailable` and keeps the survivor on air. It never
substitutes an unverified cell. A restart can delay the next tick.
See [Studio](../studio/README.md) for the paced Windows configuration.

## Failure and recovery

A transport error or deadline retires that child. Twin publishes the
survivor's complete reply once, then by default pauses input during catch-up. A single
generation replacement is allowed per slot. Recovery has two modes.

1. With the full prefix retained, Twin replays every request from frame zero
   and checks every reply. In the default mode, exceeding the byte or frame
   limit releases the prefix and emits `replay_disabled`.
2. With a positive window, Twin keeps the most recent N pairs within the same
   byte budget. Once frame zero is gone, it requires all N pairs and passes
   `--resume-at <first-retained-index>` to the new cell. Earlier replies warm
   the source state. The final replay reply must match exactly.
   With `--witness N` the last N replies must all match. N defaults to
   one and cannot exceed the checkpoint window when greater than one.
   Studio uses lead + 1 witnesses and extends the window by its lead.
   In this mode PGD5 tail confirmations travel to the surviving cells
   without advancing the picture index or entering the replay cache. A shorter
   suffix is ineligible. A complete window can form again after large packets
   leave the cache. A matching last reply alone cannot prove hidden state
   equality. Every following live pair is compared again.

`replay_started` and `restored` include `mode`, `start_frame` and `frames`.
Only `restored` admits a replacement. If no eligible history exists or the
replacement fails, `degraded` reports permanent single-engine operation.
A comparison mismatch emits `divergence` and stops the stream. Previously
published bytes cannot be withdrawn. A partial write to the caller is
never retried.

### Keeping the survivor live

Use `--hot-failover` to continue reading ticks and publishing the survivor's
replies during replacement. The initial `--prime` barrier still requires both
workers. Failure detection and retirement of the original worker still take
time. A stalled worker can cost the full live exchange deadline.

For private, self-contained packets the candidate starts on a separate
goroutine. It receives the same closed journal when `--restore` is set and
the complete prefix is available. The supervisor pins the replay packets
and queues up to 64 additional published pairs. The entire attempt shares
one timeout, the existing byte budget and the 65,536-pair limit, counting
the starting history and every subsequent pair even after eviction. A
queue overflow (`replay_backlog`), exhausted budget (`replay_limit`) or
failed replacement leaves the survivor alone for the rest of the show.

The candidate must match the prefix or checkpoint witness and every later
published reply. Twin admits it only between ticks, after it has verified
the exact current publication count. Until then planned switches are
skipped and loss of the survivor stops the stream. A replay mismatch stops
the stream when observed at a tick boundary or EOF. Survivor replies may
already have reached the caller. EOF waits for outstanding verification
under the original deadline. Background `replay_started` reports scheduling,
`worker_started` reports process creation and `restored` reports admission.

For Studio shared memory (`PULSAR_STUDIO_IO` or `PSM5` tickets) and
multi-witness commit pipelines, hot failover deliberately keeps only the
survivor after a loss. A ticket identifies mutable storage that Studio can
reuse while a background worker is catching up. Twin avoids those reads and
any replacement writes to the shared result area. It emits `degraded` with
`shared_memory` or `commit_pipeline`. A failure during the tail emits
`drain`. Twin requires an exact echo of each `PGD5` request from the
surviving cell before forwarding it. It never synthesizes a confirmation
or counts it as a new picture.

Exit 0 means at least one worker shut down cleanly after input EOF. Inspect
events for degraded operation. Exit 1 indicates runtime failure, including
a mismatch, loss of both workers, malformed input or publication error.
Exit 2 indicates invalid arguments or an unusable work directory. The process
assumes direct child engines that do not pass pipes to descendants. Twin
does not survive loss of the supervisor or host and cannot guarantee a
wall-clock frame rate during failover.

## Code and tests

`main.go` owns arguments, directory creation, diagnostics and exit status.
`worker.go` owns framing, process I/O, deadlines and cleanup. `supervisor.go`
owns selection, publication and replay admission. `cache.go` owns retention.
`recovery.go` owns the private background candidate and bounded handoff.
`recovery_test.go` gates replacement progress on live publications and
checks admission, mismatches, limits, survivor loss and ticket handling.
`supervisor_test.go` starts this package's test executable as isolated workers,
injects faults and checks the resulting stream and journals.

```powershell
go test -mod=readonly -count=1 -v ./twin
go vet -mod=readonly ./twin
```

These subprocess tests exercise the supervisor. Validate the specific cell
binary, media and show configuration separately.
