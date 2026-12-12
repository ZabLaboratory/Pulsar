# Qualify Program presentation at 144 Hz

This internal Windows harness creates a physical 1280×720 window at (320,180)
and draws `obs_render_main_texture` through `obs_display`. It refuses to run
unless OBS already reports 1280×720 at 144/1. It does not reset video, start
a recording or publish a stream.

## Build in isolation

Match the headers to the runtime and generate imports from its `obs.dll`.
`build.cmd <absolute-runtime-path>` finds MSVC through vswhere and builds
under `build/display144`. Alternatively use the matching paths with CMake.

```powershell
cmake -S tests/program-display-144 -B build/program-display-144 -A x64 `
  -DPULSAR_OBS_IMPORT_LIB=<absolute-obs.lib> -DPULSAR_LIBOBS_ROOT=<absolute-obs-source>
cmake --build build/program-display-144 --config RelWithDebInfo --parallel 1
ctest --test-dir build/program-display-144 -C RelWithDebInfo --output-on-failure
```

CPU tests alone do not load the runtime. Load the module in an isolated
runtime only. Keep temporary credentials and profiles private.

## Observe a run

Set `PULSAR_QUAL_DISPLAY_ENABLE=1`. The optional marker uses sixteen 4×8
cells at (8+4i,8), least significant bit first, white for 1, encoding the
draw counter modulo 65536. The harness draws it after Program. For an
unmarked comparison start a new process with `PULSAR_QUAL_DRAW_MARKER=0`.

```text
run-display.py --output <output-dir> --run <id> --mode batch --seconds 12 --queue on --marker on --frame-latency 0
```

The controller waits for the real 144 Hz boot and fixture readiness.
The independent observer triggers the HTTP start and measures the display.
Read `controller-state.json`. A unique `command_id` in `controller-command.json`
can request `load` with run, mode, seconds and queue, or `stop`. Across URL
changes the draw trace retains the original process run ID.

| Control | Effect |
|---|---|
| `PULSAR_QUAL_FRAME_LATENCY` | Zero leaves the window unmarked. Values 1–3 set `Pulsar.ProgramFrameLatency` before display creation. |
| `PULSAR_QUAL_DRAW_TRACE` | CSV of QPC entry/exit and video PTS buffered until callback removal. |
| `PULSAR_QUAL_DISPLAY_STOP` | Optional control file to close the window and flush observations. |
| `PULSAR_QUAL_PRESENT_TRACE` | Set to 0 to disable the bounded backend trace requested by `Pulsar.ProgramPresentTrace`. |
| `PULSAR_QUAL_PRESENT_SNAPSHOT` and `PULSAR_QUAL_PRESENT_TRACE_PATH` | JSON and CSV destinations. Read swap-chain state under the graphics lock after disabling the display and removing callbacks. Serialize outside the lock. |

Keep raw HRESULTs and counts. A failed DXGI query provides no presentation
observation. See [patch 0065](../../docs/LIBOBS-CHANGES.md#0065--opt-in-program-swap-chain-queue)
for the difference between submission, presentation and physical scanout.
