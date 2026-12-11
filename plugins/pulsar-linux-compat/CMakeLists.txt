# pulsar-linux-compat -- Linux-only replacements for nv-filters (B5)
# and the win-dshow Program/Preview return transport (B4).
# Windows: returns immediately, no target, zero impact on the live.
cmake_minimum_required(VERSION 3.28)
if(WIN32)
    message(STATUS "pulsar-linux-compat: skipped on Windows (nv-filters/win-dshow native)")
    return()
endif()
project(pulsar-linux-compat LANGUAGES C)

if(NOT DEFINED PULSAR_UPSTREAM_DIR)
    set(PULSAR_UPSTREAM_DIR "${PROJECT_SOURCE_DIR}/../../upstream")
    get_filename_component(PULSAR_UPSTREAM_DIR "${PULSAR_UPSTREAM_DIR}" ABSOLUTE)
endif()
if(NOT DEFINED PULSAR_UPSTREAM_BUILD_DIR)
    set(PULSAR_UPSTREAM_BUILD_DIR "${PULSAR_UPSTREAM_DIR}/build_ubuntu")
    get_filename_component(PULSAR_UPSTREAM_BUILD_DIR "${PULSAR_UPSTREAM_BUILD_DIR}" ABSOLUTE)
endif()
set(PULSAR_RUNDIR_CONFIG "${CMAKE_BUILD_TYPE}")
if(NOT PULSAR_RUNDIR_CONFIG)
    set(PULSAR_RUNDIR_CONFIG "Debug")
endif()
set(PULSAR_OBS_PLUGINS_DIR
    "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${PULSAR_RUNDIR_CONFIG}/lib/x86_64-linux-gnu/obs-plugins")
set(PULSAR_LIBOBS_LIB "${PULSAR_UPSTREAM_BUILD_DIR}/libobs/libobs.so")
if(NOT EXISTS "${PULSAR_LIBOBS_LIB}")
    message(FATAL_ERROR "libobs not found at ${PULSAR_LIBOBS_LIB} -- "
                        "run scripts/build-linux-fork.sh first")
endif()
if(NOT EXISTS "${PULSAR_UPSTREAM_DIR}/shared/obs-shared-memory-queue/shared-memory-queue.c")
    message(FATAL_ERROR "patched fork checkout absent (shared-memory-queue) at "
                        "${PULSAR_UPSTREAM_DIR}")
endif()

find_package(PkgConfig REQUIRED)
pkg_check_modules(FFMPEG REQUIRED libavfilter libavutil)


set(_rnnoise_src "${PULSAR_UPSTREAM_DIR}/plugins/obs-filters/rnnoise/src")
set(_rnnoise_sources
    "${_rnnoise_src}/celt_lpc.c" "${_rnnoise_src}/denoise.c"
    "${_rnnoise_src}/kiss_fft.c" "${_rnnoise_src}/pitch.c"
    "${_rnnoise_src}/rnn.c" "${_rnnoise_src}/rnn_data.c"
    "${_rnnoise_src}/rnn_reader.c")

add_library(pulsar-linux-compat MODULE
    src/plugin-main.c
    src/linux-compat-core.c
    # B3 POSIX backend (patch 0069) compiled in, same pattern as
    # tests/return-queue-safety: the queue code lives in the fork.
    "${PULSAR_UPSTREAM_DIR}/shared/obs-shared-memory-queue/shared-memory-queue.c"
    "${PULSAR_UPSTREAM_DIR}/shared/obs-tiny-nv12-scale/tiny-nv12-scale.c"
    ${_rnnoise_sources}
)
target_include_directories(pulsar-linux-compat PRIVATE
    "${PULSAR_UPSTREAM_DIR}/libobs"
    "${PULSAR_UPSTREAM_BUILD_DIR}/libobs"
    "${PULSAR_UPSTREAM_BUILD_DIR}/config"
    "${PULSAR_UPSTREAM_DIR}/shared/obs-shared-memory-queue"
    "${PULSAR_UPSTREAM_DIR}/shared/obs-tiny-nv12-scale"
    "${PULSAR_UPSTREAM_DIR}/plugins/obs-filters/rnnoise/include"
    ${FFMPEG_INCLUDE_DIRS}
)
target_link_libraries(pulsar-linux-compat PRIVATE
    "${PULSAR_LIBOBS_LIB}" ${FFMPEG_LIBRARIES})
target_link_directories(pulsar-linux-compat PRIVATE ${FFMPEG_LIBRARY_DIRS})
target_compile_definitions(pulsar-linux-compat PRIVATE COMPILE_OPUS)
target_compile_options(pulsar-linux-compat PRIVATE -Wall -Wextra)

set_target_properties(pulsar-linux-compat PROPERTIES
    PREFIX ""
    OUTPUT_NAME "pulsar-linux-compat"
    LIBRARY_OUTPUT_DIRECTORY "${PULSAR_OBS_PLUGINS_DIR}"
)
