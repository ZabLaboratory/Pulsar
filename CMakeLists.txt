cmake_minimum_required(VERSION 3.28)

# Source of truth for the version: top-level VERSION file. The packaging
# script + GitHub release workflow + npm package versions all read from
# the same place. Bumped manually on each release.
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/VERSION" PULSAR_VERSION_RAW)
string(STRIP "${PULSAR_VERSION_RAW}" PULSAR_VERSION)

project(Pulsar
    VERSION "${PULSAR_VERSION}"
    DESCRIPTION "Headless broadcast engine -- fork of OBS Studio for embedding"
    LANGUAGES C CXX
)

# Pulsar's top-level project. This file does NOT build upstream/
# itself; that happens via upstream's own CMakePresets.json driven
# by scripts/build-win.ps1. This file is invoked AFTER upstream's
# upstream build directory exists and links Pulsar-owned plugins against the
# libobs that upstream produced.

set(PULSAR_UPSTREAM_DIR "${CMAKE_CURRENT_SOURCE_DIR}/upstream" CACHE PATH
    "Upstream OBS fork source directory")
get_filename_component(PULSAR_UPSTREAM_DIR "${PULSAR_UPSTREAM_DIR}" ABSOLUTE)
# A2 (Linux): the upstream build directory is platform-named --
# build_x64 on Windows, build_ubuntu for the fork's ubuntu preset.
# Override with -DPULSAR_UPSTREAM_BUILD_DIR=... when the fork lives
# outside the in-repo upstream/ submodule (Linux: scripts/build-linux-fork.sh).
if(WIN32)
    set(PULSAR_UPSTREAM_BUILD_DEFAULT "${PULSAR_UPSTREAM_DIR}/build_x64")
else()
    set(PULSAR_UPSTREAM_BUILD_DEFAULT "${PULSAR_UPSTREAM_DIR}/build_ubuntu")
endif()
set(PULSAR_UPSTREAM_BUILD_DIR "${PULSAR_UPSTREAM_BUILD_DEFAULT}" CACHE PATH
    "External upstream OBS CMake build directory")
get_filename_component(PULSAR_UPSTREAM_BUILD_DIR "${PULSAR_UPSTREAM_BUILD_DIR}" ABSOLUTE
    BASE_DIR "${CMAKE_CURRENT_SOURCE_DIR}")
message(STATUS "Pulsar upstream build directory: ${PULSAR_UPSTREAM_BUILD_DIR}")

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# MSBuild --parallel schedules projects; without /MP each large Pulsar
# project still compiles its translation units serially. Keep the per-project
# limit bounded so concurrent Qt/CEF projects fit the hosted runner's memory.
if(MSVC)
    set(PULSAR_COMPILE_JOBS 2 CACHE STRING "MSVC compiler processes per Pulsar project")
    if(NOT PULSAR_COMPILE_JOBS MATCHES "^[1-9][0-9]*$")
        message(FATAL_ERROR "PULSAR_COMPILE_JOBS must be a positive integer")
    endif()
    add_compile_options("$<$<COMPILE_LANGUAGE:C,CXX>:/MP${PULSAR_COMPILE_JOBS}>")
endif()

option(PULSAR_BUILD_HEADLESS      "Build the pulsar-headless service exe"          ON)
option(PULSAR_BUILD_FRONTEND_STUB "Build the pulsar-frontend-stub static library"  ON)
option(PULSAR_BUILD_WEBSOCKET     "Build the pulsar-websocket plugin"              ON)
option(PULSAR_BUILD_MULTISTREAM   "Build the pulsar-multi-stream plugin"            ON)
option(PULSAR_BUILD_SCENE_SOURCE  "Build the pulsar-scene-source plugin"            ON)
option(PULSAR_BUILD_BROWSER       "Build the pulsar-browser plugin (forked CEF)"    ON)
option(PULSAR_BUILD_CAMERA_EFFECTS "Build native GPU camera effects"               ON)
option(PULSAR_BUILD_CAPTURE_EFFECTS "Build the pulsar-capture-effects plugin"      ON)
# Chantiers 6-7 (B5/B4): Linux-only nv-filters replacements + return
# outputs.  Its CMakeLists returns immediately on Windows.
option(PULSAR_BUILD_LINUX_COMPAT    "Build the pulsar-linux-compat plugin (Linux)" ON)

# Header-only, no build of its own, and needed by pulsar-multi-stream and
# by tests/nv-probe -- so it is added before both. (upstream's nv-filters
# consumes the same header by relative include path, from its own CMake
# project; see patches/0003.)
add_subdirectory(plugins/pulsar-nv-secure-load)

# Header-only, no build of its own -- the pulsar:OutputFailed reason_class
# classifier (ADR-005 §3.4, issue #182), needed identically by
# pulsar-frontend-stub and pulsar-multi-stream and by
# tests/output-classify-probe, so it is added before all three.
add_subdirectory(plugins/pulsar-output-classify)

# Order matters: pulsar-headless links pulsar-frontend-stub, so the
# subdirectory exposing that target must be added first.
if(PULSAR_BUILD_FRONTEND_STUB)
    add_subdirectory(plugins/pulsar-frontend-stub)
endif()

if(PULSAR_BUILD_HEADLESS)
    add_subdirectory(plugins/pulsar-headless)
endif()

if(PULSAR_BUILD_WEBSOCKET)
    add_subdirectory(plugins/pulsar-websocket)
endif()

if(PULSAR_BUILD_MULTISTREAM)
    add_subdirectory(plugins/pulsar-multi-stream)
endif()

if(PULSAR_BUILD_SCENE_SOURCE)
    add_subdirectory(plugins/pulsar-scene-source)
endif()

# Authored capture paint is scene-owned and separate from physical camera effects.
# A2 (Linux, iteration 3): its CMakeLists is platform-guarded like the other
# portable plugins; on by default so Windows is unchanged.
if(PULSAR_BUILD_CAPTURE_EFFECTS)
    add_subdirectory(plugins/pulsar-capture-effects)
endif()

if(PULSAR_BUILD_CAMERA_EFFECTS)
    add_subdirectory(plugins/pulsar-camera-effects)
endif()

if(PULSAR_BUILD_LINUX_COMPAT)
    add_subdirectory(plugins/pulsar-linux-compat)
endif()

if(PULSAR_BUILD_BROWSER)
    add_subdirectory(plugins/pulsar-browser)
endif()

# ----------------------------------------------------------------------------
# CTest harness: native pure-logic tests (all platforms, A4/H1) plus the
# offline probe suite (run-probes.ps1 on Windows, run-probes.sh on Linux).
#
# The probes (scripts/probe-*.py) live OUTSIDE the build tree because they
# are integration tests, not unit tests -- they need a running pulsar.exe
# + obs-websocket on a real loopback socket. Hence a single CTest entry
# that delegates to scripts/run-probes.ps1, which spawns pulsar, waits
# for the PULSAR_READY sentinel, runs every probe sequentially, then
# stops the service. Local: `cmake --build build && ctest --test-dir build
# --output-on-failure`. CI: same, wired into build.yml.
#
# probe-twitch-live.py is intentionally NOT run from here -- it needs a
# real Twitch stream key + 5 min of bandwidth, lives in live-test.yml.
# ----------------------------------------------------------------------------
enable_testing()

option(PULSAR_BUILD_TRINITY "Build Trinity processes and the Continuum engine module" ON)
if(PULSAR_BUILD_TRINITY)
    add_subdirectory(trinity)
    add_subdirectory(plugins/pulsar-continuum)
    add_dependencies(pulsar-trinity pulsar-continuum)
endif()

# A4/H1 (Linux, iteration 3): the pure-logic native tests need neither
# OBS, a GPU, nor a running Pulsar process, so they are wired on every
# platform. The intrinsically-Windows tests stay in the WIN32 block
# below (nv-probe, runtime-isolation-probe, rtwq-lifecycle,
# directshow-namespace-probe, lease-watcher, dir-hardening-probe --
# whose test body is Windows-only and would pass vacuously on Linux --
# pulsar-headless-shutdown, probe-nvenc-*, native-rtmp-receiver;
# program-display-144 and d3d11-return-transport were never wired here).
# return-queue-safety (B3, iteration 7): the shared-memory-queue now
# has a POSIX backend (patches-linux/0069), so queue-runtime-test.c
# runs on Linux too (pthread producer, same checks); its CMakeLists
# only skips when the patched fork checkout is absent.
if(WIN32)
    add_test(
        NAME    pulsar-offline-probes
        COMMAND powershell -NoProfile -ExecutionPolicy Bypass
                -File "${CMAKE_CURRENT_SOURCE_DIR}/scripts/run-probes.ps1"
        WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    )
    set_tests_properties(pulsar-offline-probes PROPERTIES
        # Must stay BELOW the CI wrapper's timeout_minutes (pipeline.yml,
        # nick-fields/retry around `ctest`, currently 300s). A passing run
        # takes ~122s (measured, run 31384751144); a real hang otherwise
        # gets externally SIGKILLed by the CI wrapper before CTest's own
        # timeout handler can fire, so `--output-on-failure` never prints
        # the buffered stdout capture -- a hang and a slow pass look
        # identical (zero output). 240s leaves CTest a ~60s margin to
        # win that race and report the exact phase it was in.
        TIMEOUT 240
        LABELS "integration"
    )

    # #167 -- DLL search-order gate for the NVIDIA SDK loads. Unlike the
    # probes above it needs no pulsar.exe, no GPU and no NVIDIA SDK: it
    # tests a loader property with its own fixture DLLs, which is what
    # lets criterion 3 (first level) gate the merge.
    add_subdirectory(tests/nv-probe)

    # #201 -- ADR-005 §5 R10 (Amendment 1) directory/temp-file hardening:
    # atomic protected-DACL creation, reparse-point refusal, owner
    # verification, no-reopen temp file handle, orphaned .tmp sweep --
    # built from the real plugins/pulsar-headless/dir-hardening.cpp
    # translation unit (see tests/dir-hardening-probe/dir-hardening-probe-test.cpp).
    add_subdirectory(tests/dir-hardening-probe)

    # #243 -- runtime identity, crash-safe instance lock and the singleton
    # DirectShow legacy-alias lease. This links the production utility rather
    # than a test mirror and exercises four concurrent namespaces, canonical
    # cross-root/physical-directory authorities, alias hardening, and
    # acquire/refusal/release/abandoned-recovery of both lock classes.
    add_subdirectory(tests/runtime-isolation-probe)
    add_subdirectory(tests/rtwq-lifecycle)

    # #248 -- the producer (C) and DirectShow consumer (C++) must take the
    # same fail-closed namespace decision before either can touch a named
    # shared-memory queue.  This probe includes the production C-compatible
    # helper after the lexical upstream patch series has been applied.
    add_subdirectory(tests/directshow-namespace-probe)

    # #254 -- the producer-owned registration pipe must place
    # FILE_FLAG_FIRST_PIPE_INSTANCE in CreateNamedPipeW's openMode, not its
    # pipeMode. Exercise both return lanes with the native Win32 API.
    add_subdirectory(tests/lease-watcher)

    add_subdirectory(tests/probe-nvenc-ready-drain)
    add_subdirectory(tests/probe-nvenc-async-output)
    add_subdirectory(tests/native-rtmp-receiver)

    # #249 -- admission, in-flight callback accounting, and CEF close
    # finalization share one linearization point. This native test forces the
    # close/admission interleaving without requiring OBS or a running CEF.
    add_subdirectory(tests/pulsar-headless-shutdown)

    # #249 -- /SUBSYSTEM:WINDOWS Pulsar is spawned with stdout redirected to
    # a pipe by the real probe. Prove its anonymous inherited event control
    # path releases both runtime leases without falling back to kill().
    if(TARGET pulsar-headless)
        add_test(
            NAME pulsar-headless-graceful-shutdown
            # Resolve Python through the runner PATH at test execution time.
            # The CI job installs websockets after setup-python; baking the
            # configure-time interpreter here can select a different Python
            # minor with no probe dependencies.
            COMMAND python
                    "${CMAKE_CURRENT_SOURCE_DIR}/tests/pulsar-headless-shutdown/test_graceful_shutdown.py"
                    "$<TARGET_FILE:pulsar-headless>"
            WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
        )
        set_tests_properties(pulsar-headless-graceful-shutdown PROPERTIES
            TIMEOUT 120
            LABELS "integration;runtime"
        )
    endif()
endif()

# --- Pure-logic native tests (Windows and Linux, A4/H1) -------------------
# #177 -- fail-closed regression for obs-websocket's IsDebugEnabled().
# No pulsar binary, no libobs/Qt: a boolean-predicate mirror is enough to
# gate the merge (see tests/ws-debug-probe/ws-debug-probe-test.cpp).
add_subdirectory(tests/ws-debug-probe)

# #183 -- ADR-005 §3.1-§3.2 log handler: formatting + two-layer
# redaction + rotation, built from the real
# plugins/pulsar-headless/log-handler.cpp translation unit. The ACL
# case inside is Windows-guarded; the rest runs everywhere.
add_subdirectory(tests/log-handler-probe)

# #182 -- regression gate for the pulsar:OutputFailed reason_class
# classifier (ADR-005 §3.4). Pure function of (is_local_output, code,
# last_error); no libobs/Qt.
add_subdirectory(tests/output-classify-probe)

# #186 -- regression gate for the pulsar:OutputAttemptSettled
# outcome/reason_class-absence contract (ADR-005 §3.5).
add_subdirectory(tests/output-attempt-settled-probe)

# #249 -- the rollback trigger is parsed by the same header-only helper
# used by the frontend, so whitespace/sign/zero/overflow values cannot
# silently arm or disarm a drill. Native truth tables, no OBS/GPU/process.
add_subdirectory(tests/dual-lane-config)
add_subdirectory(tests/pulsar-transition-controller)
# Links the frontend stub's pure parser object; registers only when the
# stub target exists (its own CMakeLists guards on that).
add_subdirectory(tests/pulsar-media-transition)
# Extracts obs_view_apply_pending_atomic_swap from the patched fork
# source (PULSAR_UPSTREAM_DIR) and exercises it standalone. Skipped --
# loudly, not silently -- when the fork checkout is absent, so a
# pure-logic-only configure still works.
if(EXISTS "${PULSAR_UPSTREAM_DIR}/libobs/obs-view.c")
    add_subdirectory(tests/equal-view-swap)
else()
    message(WARNING
        "equal-view-swap test skipped: ${PULSAR_UPSTREAM_DIR}/libobs/obs-view.c "
        "not found (patched fork checkout absent)")
endif()
# B3 (iteration 7): POSIX shared-memory-queue runtime test.
add_subdirectory(tests/return-queue-safety)
# Iteration 4 (Linux socle D2/ROI + D5/IDR): ROI + request_keyframe
# calls against the real fork libobs/obs-x264. Its CMakeLists returns
# early on Windows and when the fork build is absent.
add_subdirectory(tests/encoder-roi-probe)
# Iteration 5 (Linux socle F1 presentation): windowed EGL present
# probe (obs_display under Xvfb/llvmpipe + patch 0068 counters).
# Its CMakeLists returns early on Windows and when the fork build
# is absent.
add_subdirectory(tests/program-present-linux-probe)
# Chantiers 6-7: afftdn/gblur/chromakey signal proofs, YUY2 packing,
# B3 return transport inter-process, module registration (obs-filters
# RNNoise + linux-v4l2 virtualcam_output + pulsar-linux-compat).
add_subdirectory(tests/linux-compat-probe)

if(NOT WIN32)
    # H2 (Linux): shell equivalent of run-probes.ps1 for the portable
    # probes -- spawns the Linux `pulsar` binary under Xvfb, runs the
    # loopback + plugin-registration probes against it, SIGTERMs it.
    if(TARGET pulsar-headless)
        add_test(
            NAME    pulsar-offline-probes-linux
            # Via bash explicitly: push_files does not preserve the
            # executable bit, so a fresh checkout may have it at 644.
            COMMAND bash "${CMAKE_CURRENT_SOURCE_DIR}/scripts/run-probes.sh"
                    --exe "$<TARGET_FILE:pulsar-headless>"
            WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
        )
        set_tests_properties(pulsar-offline-probes-linux PROPERTIES
            TIMEOUT 240
            LABELS "integration"
        )
    endif()
endif()
