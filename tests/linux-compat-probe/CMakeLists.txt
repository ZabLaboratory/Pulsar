# linux-compat-probe (chantiers 6-7): signal proofs for the Linux
# nv-filters replacements + return transport + module registration.
# Linux only; skipped loudly when the patched fork build is absent.
if(WIN32)
    return()
endif()
if(NOT EXISTS "${PULSAR_UPSTREAM_DIR}/shared/obs-shared-memory-queue/shared-memory-queue.c"
   OR NOT EXISTS "${PULSAR_UPSTREAM_BUILD_DIR}/libobs/libobs.so")
    message(WARNING "linux-compat-probe skipped: patched fork build absent")
    return()
endif()

find_package(PkgConfig REQUIRED)
pkg_check_modules(FFMPEG_PROBE REQUIRED libavfilter libavutil)
find_package(Threads REQUIRED)


set(_rnnoise_src "${PULSAR_UPSTREAM_DIR}/plugins/obs-filters/rnnoise/src")
set(_rnnoise_sources
    "${_rnnoise_src}/celt_lpc.c" "${_rnnoise_src}/denoise.c"
    "${_rnnoise_src}/kiss_fft.c" "${_rnnoise_src}/pitch.c"
    "${_rnnoise_src}/rnn.c" "${_rnnoise_src}/rnn_data.c"
    "${_rnnoise_src}/rnn_reader.c")

add_executable(linux-compat-probe
    linux-compat-probe.c
    "${CMAKE_SOURCE_DIR}/plugins/pulsar-linux-compat/src/linux-compat-core.c"
    "${PULSAR_UPSTREAM_DIR}/shared/obs-shared-memory-queue/shared-memory-queue.c"
    "${PULSAR_UPSTREAM_DIR}/shared/obs-tiny-nv12-scale/tiny-nv12-scale.c"
    ${_rnnoise_sources}
)
target_include_directories(linux-compat-probe PRIVATE
    "${CMAKE_SOURCE_DIR}/plugins/pulsar-linux-compat/src"
    "${PULSAR_UPSTREAM_DIR}/libobs"
    "${PULSAR_UPSTREAM_BUILD_DIR}/libobs"
    "${PULSAR_UPSTREAM_BUILD_DIR}/config"
    "${PULSAR_UPSTREAM_DIR}/shared/obs-shared-memory-queue"
    "${PULSAR_UPSTREAM_DIR}/shared/obs-tiny-nv12-scale"
    "${PULSAR_UPSTREAM_DIR}/plugins/obs-filters/rnnoise/include"
    ${FFMPEG_PROBE_INCLUDE_DIRS}
)
target_link_libraries(linux-compat-probe PRIVATE
    "${PULSAR_UPSTREAM_BUILD_DIR}/libobs/libobs.so"
    ${FFMPEG_PROBE_LIBRARIES} Threads::Threads m)
target_link_directories(linux-compat-probe PRIVATE ${FFMPEG_PROBE_LIBRARY_DIRS})
target_compile_definitions(linux-compat-probe PRIVATE COMPILE_OPUS)
target_compile_options(linux-compat-probe PRIVATE -Wall -Wextra)
set_target_properties(linux-compat-probe PROPERTIES
    BUILD_RPATH "${PULSAR_UPSTREAM_BUILD_DIR}/libobs")

set(_rundir_plugins
    "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${CMAKE_BUILD_TYPE}/lib/x86_64-linux-gnu/obs-plugins")
find_program(_xvfb_run_compat xvfb-run)
if(_xvfb_run_compat)
    set(_compat_cmd "${_xvfb_run_compat}" -a $<TARGET_FILE:linux-compat-probe>)
else()
    set(_compat_cmd linux-compat-probe)
endif()
add_test(NAME linux-compat-probe
    COMMAND ${_compat_cmd}
        "${_rundir_plugins}/pulsar-linux-compat.so"
        "${PULSAR_UPSTREAM_BUILD_DIR}/plugins/obs-filters/obs-filters.so"
        "${PULSAR_UPSTREAM_BUILD_DIR}/plugins/linux-v4l2/linux-v4l2.so")
set_tests_properties(linux-compat-probe PROPERTIES TIMEOUT 60)
