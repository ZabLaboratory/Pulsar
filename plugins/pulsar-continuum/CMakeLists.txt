# pulsar-continuum -- libobs plugin (loaded as module by obs_load_all_modules)
# forwarding engine facts to the continuum_writer. INERT unless
# PULSAR_CONTINUUM_SOCKET is set. Same platform rules as pulsar-scene-source:
# caller may override PULSAR_UPSTREAM_DIR / PULSAR_UPSTREAM_BUILD_DIR.
# Not wired into the Pulsar root build yet (decision for Mathias); build
# standalone against a built upstream, module lands in the rundir plugins dir.
cmake_minimum_required(VERSION 3.28)
project(pulsar-continuum LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(NOT DEFINED PULSAR_UPSTREAM_DIR)
    set(PULSAR_UPSTREAM_DIR "${PROJECT_SOURCE_DIR}/../../upstream")
    get_filename_component(PULSAR_UPSTREAM_DIR "${PULSAR_UPSTREAM_DIR}" ABSOLUTE)
endif()
if(NOT DEFINED PULSAR_UPSTREAM_BUILD_DIR)
    if(WIN32)
        set(PULSAR_UPSTREAM_BUILD_DIR "${PULSAR_UPSTREAM_DIR}/build_x64")
    else()
        set(PULSAR_UPSTREAM_BUILD_DIR "${PULSAR_UPSTREAM_DIR}/build_ubuntu")
    endif()
    get_filename_component(PULSAR_UPSTREAM_BUILD_DIR "${PULSAR_UPSTREAM_BUILD_DIR}" ABSOLUTE)
endif()
if(WIN32)
    set(PULSAR_RUNDIR_CONFIG "RelWithDebInfo")
else()
    set(PULSAR_RUNDIR_CONFIG "${CMAKE_BUILD_TYPE}")
    if(NOT PULSAR_RUNDIR_CONFIG)
        set(PULSAR_RUNDIR_CONFIG "Debug")
    endif()
endif()
set(PULSAR_LIBOBS_HEADERS       "${PULSAR_UPSTREAM_DIR}/libobs")
set(PULSAR_LIBOBS_BUILD         "${PULSAR_UPSTREAM_BUILD_DIR}/libobs")
set(PULSAR_LIBOBS_CONFIG        "${PULSAR_UPSTREAM_BUILD_DIR}/config")
set(PULSAR_FRONTEND_API_HEADERS "${PULSAR_UPSTREAM_DIR}/frontend/api")
if(WIN32)
    set(PULSAR_LIBOBS_LIB       "${PULSAR_LIBOBS_BUILD}/RelWithDebInfo/obs.lib")
    set(PULSAR_FRONTEND_API_LIB "${PULSAR_UPSTREAM_BUILD_DIR}/frontend/api/RelWithDebInfo/obs-frontend-api.lib")
    set(PULSAR_OBS_PLUGINS_DIR  "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/RelWithDebInfo/obs-plugins/64bit")
else()
    set(PULSAR_LIBOBS_LIB       "${PULSAR_LIBOBS_BUILD}/libobs.so")
    set(PULSAR_FRONTEND_API_LIB "${PULSAR_UPSTREAM_BUILD_DIR}/frontend/api/libobs-frontend-api.so")
    set(PULSAR_OBS_PLUGINS_DIR  "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${PULSAR_RUNDIR_CONFIG}/lib/x86_64-linux-gnu/obs-plugins")
endif()
if(NOT EXISTS "${PULSAR_LIBOBS_LIB}")
    message(FATAL_ERROR "libobs import library not found at ${PULSAR_LIBOBS_LIB}. Build upstream first.")
endif()
if(NOT EXISTS "${PULSAR_FRONTEND_API_LIB}")
    message(FATAL_ERROR "obs-frontend-api import library not found at ${PULSAR_FRONTEND_API_LIB}.")
endif()

add_library(pulsar-continuum MODULE src/plugin-main.cpp)
target_include_directories(pulsar-continuum PRIVATE
    "${PULSAR_LIBOBS_HEADERS}" "${PULSAR_LIBOBS_BUILD}" "${PULSAR_LIBOBS_CONFIG}"
    "${PULSAR_FRONTEND_API_HEADERS}")
target_link_libraries(pulsar-continuum PRIVATE
    "${PULSAR_LIBOBS_LIB}" "${PULSAR_FRONTEND_API_LIB}")
set_target_properties(pulsar-continuum PROPERTIES
    PREFIX "" OUTPUT_NAME "pulsar-continuum"
    LIBRARY_OUTPUT_DIRECTORY "${PULSAR_OBS_PLUGINS_DIR}"
    RUNTIME_OUTPUT_DIRECTORY "${PULSAR_OBS_PLUGINS_DIR}")
