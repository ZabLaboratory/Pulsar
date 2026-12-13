# Continuum

Continuum is Pulsar's journal, recovery and replay component. The
[C++17 library](include/continuum/continuum.h) records ordered events.
A controller chooses intent. Pulsar observes what the engine executed.
Engine journals contain show metadata, including source names. Store
recorded media and any retained input packets separately.

The standalone `continuum_tool` also handles sealed input tracks and
sparse variants for interactive replay. See the [data flows](../../docs/ARCHITECTURE.md#continuum-data-flows)
for the inputs and ownership of each path.

## Rehearse a different decision

Use [interactive replay](../../docs/trinity/continuum-replay.md) to record
an input track, branch before an order and inspect or replace the inputs.
The [session](tools/timeline_session.cpp) asks a matching external
controller to resimulate and render. The [track and branch
store](tools/timeline.cpp) uses sealed v2 journals. The
[example race](examples/race.py) runs without a broadcast engine.
[Protocol tests](tests/timeline.py) cover refusal, persistence and
recomputation of changed inputs.

## Read a closed journal

```sh
continuum_tool verify show.journal
continuum_tool replay show.journal --from-seq 10 --to-seq 25
continuum_tool export-edl show.journal edit.edl --fps 25
continuum_tool parse-edl edit.edl --fps 25
```

Check both the exit code and `torn_tail=0`. Verification reports an
incomplete last line without changing the file. Replay and export refuse
such an input. An invalid complete record fails validation. Preserve the
original before reopening for writing, which recovers an incomplete tail.
Replay bounds are inclusive. EDL export derives segments from Takes on
an integer frame grid. Check the resulting timecodes against the media.

## Recover retained inputs after an interruption

Stop the writers and preserve the original files. Use a private local
directory, a Studio `--rows --retain` recording and one worker journal
starting at tick zero. The destination must be new. Allow space for a
second copy of the retained prefix.

```sh
continuum_tool salvage inputs.pcf workers/worker-1-1.journal recovered
continuum_tool verify recovered/worker.journal
pulsar-cell --journal rebuilt.journal --restore recovered/worker.journal < recovered/inputs.pcf > rebuilt.pgr
```

Use a binary-safe shell such as cmd.exe or sh. Check each exit status.
Choose fresh names for both rebuild files. Require `torn_tail=0` and
the reported recovery count on verification. The final step re-renders
and checks the recorded route, cursors and output digest for every frame.
For [Studio reconstruction](../studio/README.md), use a copy of the
show manifest with the recovered frame count and no cues.

`salvage` copies the shorter complete prefix. Optional `--frames N`
further limits the copy to at most N frames, starting at zero. The tool
still checks both files to EOF. It reports the copied count as `frames`,
both complete counts as `input_frames` and `journal_frames`, and the
discarded incomplete suffixes as `input_torn_bytes` and
`journal_torn_bytes`. An unfinished length, body or final journal line
may be dropped. A complete invalid chain, bad packet structure, changed
format, unmatched tick, paired input digest mismatch or empty intersection
fails recovery. Unpaired media has no matching digest and is never copied.
Use only a successful result. An interrupted recovery can leave partial
files. Start over in a fresh directory.

The [cell format](../cell/README.md) excludes the recorded control line
from the input digest. Restore takes the route from the journal. Keep the
originals trusted and protected. A valid chain alone cannot authenticate
the recording. Studio retains requests before processing and a cell can
prepare frames ahead of playout. **`on_air=unknown`** applies even when
both counts agree. Check receiver evidence separately.

`tools/salvage.cpp` streams one packet (128 MiB maximum) and one journal
record (16 KiB plus LF) at a time. Hash scratch space is bounded by the
largest digest part. `verify_record` advances the journal anchor only
after the normal canonical and hash checks succeed. The standalone
`verify` and cell restore commands still load the journal into memory.

## Storage and retention

`Journal::open` holds a single writer lock. Appends flush by default.
A writer that explicitly disables per-entry flushing can call
`Journal::flush()` as a group durability barrier. A failed barrier
permanently invalidates that open writer. The optional [Studio](../studio/README.md)
pipeline confirms a group only after this call succeeds.
Version 2 uses length-delimited hash inputs and reads older v1 chains.
Sequence and media time checks detect corrupt order. Keep a trusted
external head hash if replacement of the journal is a concern. Direct
mode retains the loaded events in memory. Arrange offline retention
between shows and monitor available space. Back up the journal first.

```sh
continuum_tool compact show.journal 100 archived.journal segments.manifest
continuum_tool verify-manifest . segments.manifest
```

Compaction rewrites the active file. Use distinct files in one directory
and verify the manifest before pruning. Anchored segments require the
previous hash, first sequence and lower media bound. See
`tools/continuum_tool.cpp` for the command signatures.

## Connect the engine or a POSIX writer

Set `PULSAR_CONTINUUM_JOURNAL` for direct capture by the [engine
module](../../plugins/pulsar-continuum/README.md) on Windows or POSIX. The
optional POSIX `continuum_writer` accepts newline-delimited JSON over a
Unix socket. Set `CONTINUUM_WRITER_TOKEN` on the writer and the matching
`PULSAR_CONTINUUM_TOKEN` on the emitter in a private environment.
Use `PULSAR_CONTINUUM_SOCKET` instead of the direct journal path on the
engine. Use a private parent directory and trusted local clients. The
shared token cannot establish who claims an emitter role.

| Emitter | Accepted events |
| --- | --- |
| `controller` or `orion` | `intent`, `abort`, `marker` |
| `engine` | `take`, `mutation`, `output_start`, `output_end`, `discontinuity`, `marker` |
| `iso` | `marker`, `discontinuity` |
| `replay` | `marker` |

The [writer](tools/continuum_writer.cpp) acknowledges a successful
append with `ok`, `seq` and `hash`. Bound each identifier to 128 bytes,
the stored payload including annotations to 8,192 bytes and a line to
16 KiB. Supply an explicit `intent_id`. With no ID on a Take, the writer
can associate the oldest pending intent matching source and output.
Pending intents expire against wall time as events arrive, after 30
seconds by default. Inspect `correlated=writer`, `media_estimated=writer`
and `media_clamped_from` before relying on timing or correlation.
A writer acknowledgement records an event. Consult the [Trinity
handbook](../../docs/trinity/README.md) for the separate Program checks.

Automatic writer rotation is off unless `--rotate-bytes` is positive.
Set `--keep-segments` to control retained segments (default 24). Keep
the manifest and remaining segments together for verification.

## Test the library from the repository root

```sh
cmake -S trinity/continuum -B build/continuum
cmake --build build/continuum --config Release
ctest --test-dir build/continuum -C Release --output-on-failure
```

`tests/continuum_tests.cpp` exercises the journal API. The CLI regression
in `tests/read_only.cmake` checks missing paths, aliases and torn tails.
With Python installed, `tests/salvage.py` checks prefix recovery and
corruption refusal. A Trinity build adds an interrupted cell and
byte-for-byte reconstruction checks to the same test.
`tools/prove.py`, `tools/prove_complete.py` and `tools/show_e2e.py` are
optional validation scripts with platform-specific prerequisites.
