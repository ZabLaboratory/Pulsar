# Continuum

The C++17 library in `include/continuum/continuum.h` and `src/continuum.cpp`
records ordered events. A controller chooses intent. Pulsar observes what
the engine executed. The journal stores metadata, including source names,
and contains no recorded media. Protect the directory as show data.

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

## Storage and retention

`Journal::open` holds a single writer lock. Appends flush by default.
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

## Integration and tests

The engine module supports a direct journal on Windows and POSIX. The
optional POSIX `continuum_writer` accepts newline-delimited JSON over a
Unix socket. Set `CONTINUUM_WRITER_TOKEN` on the writer and the matching
`PULSAR_CONTINUUM_TOKEN` on the emitter in a private environment.
The controller role may send intent, abort and marker events. The shared
token grants socket access and cannot authenticate individual roles.
Use a private parent directory and trusted local clients.

```sh
cmake -S trinity/continuum -B build/continuum
cmake --build build/continuum --config Release
ctest --test-dir build/continuum -C Release --output-on-failure
```

`tests/continuum_tests.cpp` exercises the journal API. The CLI regression
in `tests/read_only.cmake` checks missing paths, aliases and torn tails.
`tools/prove.py`, `tools/prove_complete.py` and `tools/show_e2e.py` are
optional validation scripts with platform-specific prerequisites.
