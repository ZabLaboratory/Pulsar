# pulsar-browser -- libobs plugin (forked from upstream obs-browser)
# providing browser_source rendering via Chromium Embedded Framework.
#
# Why a fork (Phase 13.4):
#   - We build without Qt linkage (full headless ; every Qt usage in
#     upstream is gated behind ENABLE_BROWSER_QT_LOOP, which we leave
#     undefined and hand-wrap where upstream forgot the guard).
#   - We need to inject `--no-sandbox` via OnBeforeCommandLineProcessing
#     because we build CEF without the sandbox SDK ; the renderer
#     subprocess fails to init otherwise.
#   - We rename the subprocess helper to `pulsar-browser-page` so
#     it cannot be confused with the upstream binary.
#
# build-win.ps1 disables the unused upstream obs-browser build (and removes
# stale copies on incremental builds), so libobs only sees pulsar-browser.dll
# at obs_load_all_modules time. Same `browser_source` source kind,
# identical from libobs's perspective.
#
# Linux (chantier 5, blocage F2) : same plugin, CEF Linux 6533
# provisioned by scripts/fetch-cef-linux.sh (official CEF binary,
# Chromium 127.0.6533.120, same as the Windows vendored build).
# The Windows path below is unchanged; every Windows-only item
# (/MT, d3d11/dxgi/Ws2_32, w32-pthreads, WIN32 helper, .lib/.dll
# staging) is guarded by if(WIN32). See docs/linux-port/BROWSER.md.

cmake_minimum_required(VERSION 3.28)
project(pulsar-browser LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(WIN32)
    # CEF on Windows ships its libcef.dll built against the static MSVC
    # runtime (/MT). Anything that links libcef.lib + libcef_dll_wrapper.lib
    # must compile with the same /MT flag, otherwise the linker reports
    # RuntimeLibrary mismatches against every .obj in libcef_dll_wrapper.
    # Set the modern CMake variable BEFORE add_subdirectory(libcef_dll) so
    # the wrapper inherits the right flag too.
    set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
    cmake_policy(SET CMP0091 NEW)
endif()

# A2 (Linux) platform rules, same as the other portable plugins: a caller
# may override PULSAR_UPSTREAM_DIR / PULSAR_UPSTREAM_BUILD_DIR; the default
# build directory is build_x64 on Windows, build_ubuntu on Linux.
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

set(PULSAR_LIBOBS_HEADERS         "${PULSAR_UPSTREAM_DIR}/libobs")
set(PULSAR_LIBOBS_BUILD           "${PULSAR_UPSTREAM_BUILD_DIR}/libobs")
set(PULSAR_LIBOBS_CONFIG          "${PULSAR_UPSTREAM_BUILD_DIR}/config")
set(PULSAR_FRONTEND_API_HEADERS   "${PULSAR_UPSTREAM_DIR}/frontend/api")
set(PULSAR_WEBSOCKET_API_HEADERS  "${PROJECT_SOURCE_DIR}/../pulsar-websocket/lib")
if(WIN32)
    set(PULSAR_LIBOBS_LIB         "${PULSAR_LIBOBS_BUILD}/RelWithDebInfo/obs.lib")
    set(PULSAR_FRONTEND_API_LIB   "${PULSAR_UPSTREAM_BUILD_DIR}/frontend/api/RelWithDebInfo/obs-frontend-api.lib")
    set(PULSAR_OBS_PLUGINS_DIR    "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/RelWithDebInfo/obs-plugins/64bit")
    set(PULSAR_OBS_BIN_DIR        "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/RelWithDebInfo/bin/64bit")
else()
    set(PULSAR_LIBOBS_LIB         "${PULSAR_LIBOBS_BUILD}/libobs.so")
    set(PULSAR_FRONTEND_API_LIB   "${PULSAR_UPSTREAM_BUILD_DIR}/frontend/api/libobs-frontend-api.so")
    set(PULSAR_OBS_PLUGINS_DIR    "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${PULSAR_RUNDIR_CONFIG}/lib/x86_64-linux-gnu/obs-plugins")
    set(PULSAR_OBS_BIN_DIR        "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${PULSAR_RUNDIR_CONFIG}/bin")
endif()

if(NOT EXISTS "${PULSAR_LIBOBS_LIB}")
    message(FATAL_ERROR
        "libobs library not found at ${PULSAR_LIBOBS_LIB}.\n"
        "Build upstream first: scripts/build-win.ps1 -Full (Windows) or "
        "scripts/build-linux-fork.sh (Linux).")
endif()

# CEF -- vendored in upstream/.deps/cef_binary_6533_windows_x64/ on
# Windows; on Linux provisioned by scripts/fetch-cef-linux.sh into
# <repo>/.deps/cef_binary_6533_linux_x64 (or upstream/.deps/, or an
# explicit -DPULSAR_CEF_ROOT=<dir>).
set(PULSAR_CEF_ROOT "" CACHE PATH "CEF binary distribution root (Linux override)")
if(PULSAR_CEF_ROOT)
    set(CEF_ROOT_DIR "${PULSAR_CEF_ROOT}")
elseif(WIN32)
    file(GLOB CEF_DEPS_DIRS "${PULSAR_UPSTREAM_DIR}/.deps/cef_binary_*")
    if(NOT CEF_DEPS_DIRS)
        message(FATAL_ERROR
            "CEF binary distribution not found under ${PULSAR_UPSTREAM_DIR}/.deps/.\n"
            "Run scripts/build-win.ps1 -Full first to fetch it.")
    endif()
    list(GET CEF_DEPS_DIRS 0 CEF_ROOT_DIR)
else()
    file(GLOB CEF_DEPS_DIRS
        "${PROJECT_SOURCE_DIR}/../../.deps/cef_binary_*linux*"
        "${PULSAR_UPSTREAM_DIR}/.deps/cef_binary_*linux*")
    if(NOT CEF_DEPS_DIRS)
        message(FATAL_ERROR
            "CEF Linux binary distribution not found.\n"
            "Run scripts/fetch-cef-linux.sh first (or pass -DPULSAR_CEF_ROOT=<dir>).")
    endif()
    list(GET CEF_DEPS_DIRS 0 CEF_ROOT_DIR)
endif()
message(STATUS "Pulsar browser : using CEF at ${CEF_ROOT_DIR}")

# nlohmann_json -- from obs-deps on Windows, system package on Linux
# (nlohmann-json3-dev, part of the fork's apt dependency list).
if(WIN32)
    file(GLOB OBS_DEPS_X64 "${PULSAR_UPSTREAM_DIR}/.deps/obs-deps-*-x64")
    if(NOT OBS_DEPS_X64)
        message(FATAL_ERROR
            "obs-deps not found under ${PULSAR_UPSTREAM_DIR}/.deps/.\n"
            "Run scripts/build-win.ps1 -Full first to fetch it.")
    endif()
    list(GET OBS_DEPS_X64 0 PULSAR_OBS_DEPS_X64)
    set(nlohmann_json_DIR "${PULSAR_OBS_DEPS_X64}/share/cmake/nlohmann_json")
endif()
find_package(nlohmann_json 3.11 REQUIRED)

# PULSAR: NO Qt linkage. The fork is full headless — every Qt usage
# in upstream obs-browser is gated behind ENABLE_BROWSER_QT_LOOP
# (which we deliberately leave undefined) or has been wrapped in
# `#ifdef ENABLE_BROWSER_QT_LOOP` in our fork (browser-client.cpp,
# obs-browser-source.cpp). The `OnTooltip` callback became a no-op
# returning false so CEF falls back to native default behaviour.
# Result : zero Qt headers, zero Qt6 link, no QApplication anywhere.

# CEF cmake helpers + targets (CEF::Wrapper, CEF::Library). FindCEF.cmake
# requires CEF_ROOT to be set before find_package — not just on the
# module path.
set(CEF_ROOT "${CEF_ROOT_DIR}")
list(APPEND CMAKE_MODULE_PATH "${CEF_ROOT_DIR}/cmake")
find_package(CEF 95 REQUIRED)

# Shared-texture path. Windows: D3D11 shared handle, always on (the
# vendored OBS CEF build). Linux: EGL/DMA-BUF via
# gs_texture_create_from_dmabuf (browser-client.cpp, drm-format.cpp),
# which needs the OBS CEF fork's CEF_OSR_EXTRA_INFO extension
# (CefAcceleratedPaintInfo planes/fds/modifier). The official CEF
# 6533 binary does not carry it, so with stock CEF the plugin builds
# the software OnPaint path instead -- cef-headers.hpp only defines
# ENABLE_BROWSER_SHARED_TEXTURE on Linux when CEF_OSR_EXTRA_INFO is
# present, and we must not force the define here or the DMA-BUF code
# stops compiling against stock headers. Detection is by header
# content, so dropping an OBS-fork CEF Linux build into .deps turns
# the DMA-BUF path on with no CMake change. Proving that path still
# requires a Linux machine with a GPU (no /dev/dri in the VM).
set(PULSAR_BROWSER_SHARED_TEXTURE OFF)
if(WIN32)
    set(PULSAR_BROWSER_SHARED_TEXTURE ON)
else()
    file(STRINGS "${CEF_ROOT_DIR}/include/cef_version.h" _cef_osr_extra
         REGEX "CEF_OSR_EXTRA_INFO")
    if(_cef_osr_extra)
        set(PULSAR_BROWSER_SHARED_TEXTURE ON)
        message(STATUS "Pulsar browser: CEF_OSR_EXTRA_INFO present, DMA-BUF shared-texture path ON")
    else()
        message(STATUS "Pulsar browser: stock CEF (no CEF_OSR_EXTRA_INFO), software OnPaint path; DMA-BUF needs the OBS CEF fork + a GPU machine")
    endif()
endif()

# The pinned OBS CEF distribution already contains the /MT Release and /MTd
# Debug wrappers used by upstream FindCEF.cmake. Recompiling this unmodified
# third-party wrapper costs minutes on a cold hosted build. Consume the same
# prebuilt dependency as OBS; retain a source-build switch for CEF development
# and a source fallback for distributions without these Windows libraries.
# Linux has no prebuilt wrapper in the official distribution: build it.
option(PULSAR_REBUILD_CEF_WRAPPER "Build CEF wrapper from source instead of the pinned prebuilt library" OFF)
set(_cef_wrapper_release "${CEF_ROOT_DIR}/build/libcef_dll_wrapper/Release/libcef_dll_wrapper.lib")
set(_cef_wrapper_debug "${CEF_ROOT_DIR}/build/libcef_dll_wrapper/Debug/libcef_dll_wrapper.lib")
if(WIN32 AND NOT PULSAR_REBUILD_CEF_WRAPPER AND EXISTS "${_cef_wrapper_release}" AND EXISTS "${_cef_wrapper_debug}")
    add_library(libcef_dll_wrapper STATIC IMPORTED)
    set_target_properties(libcef_dll_wrapper PROPERTIES
        IMPORTED_CONFIGURATIONS "Debug;Release"
        IMPORTED_LOCATION_DEBUG "${_cef_wrapper_debug}"
        IMPORTED_LOCATION_RELEASE "${_cef_wrapper_release}"
        MAP_IMPORTED_CONFIG_RELWITHDEBINFO Release
        MAP_IMPORTED_CONFIG_MINSIZEREL Release
    )
    message(STATUS "Pulsar browser: using pinned prebuilt CEF wrapper (same library as upstream OBS)")
else()
    add_subdirectory("${CEF_ROOT_DIR}/libcef_dll" libcef_dll_wrapper)
endif()

if(WIN32)
    set(_pulsar_ip_string_source deps/ip-string-windows.cpp)
    set(_pulsar_cef_library "${CEF_ROOT_DIR}/Release/libcef.lib")
else()
    # POSIX equivalent (inet_pton) already carried from upstream
    # obs-browser; same checkForIpv4/6String contract.
    set(_pulsar_ip_string_source deps/ip-string-posix.cpp)
    set(_pulsar_cef_library "${CEF_ROOT_DIR}/Release/libcef.so")
endif()

# ----------------------------------------------------------------------------
# pulsar-browser -- the libobs plugin loaded by obs_load_all_modules.
# ----------------------------------------------------------------------------
add_library(pulsar-browser MODULE
    browser-app.cpp
    browser-app.hpp
    browser-client.cpp
    browser-client.hpp
    browser-render-callback-gate.hpp
    ready-texture-order.hpp
    ready-texture-queue.hpp
    browser-source-task-state.hpp
    browser-scheme.cpp
    browser-scheme.hpp
    browser-version.h
    cef-headers.hpp
    deps/base64/base64.cpp
    deps/base64/base64.hpp
    ${_pulsar_ip_string_source}
    deps/ip-string.hpp
    deps/signal-restore.cpp
    deps/signal-restore.hpp
    deps/wide-string.cpp
    deps/wide-string.hpp
    obs-browser-plugin.cpp
    obs-browser-source.cpp
    obs-browser-source.hpp
)
if(NOT WIN32 AND PULSAR_BROWSER_SHARED_TEXTURE)
    target_sources(pulsar-browser PRIVATE drm-format.cpp drm-format.hpp)
endif()

target_include_directories(pulsar-browser PRIVATE
    "${PROJECT_SOURCE_DIR}"
    "${PROJECT_SOURCE_DIR}/deps"
    "${PULSAR_LIBOBS_HEADERS}"
    "${PULSAR_LIBOBS_BUILD}"
    "${PULSAR_LIBOBS_CONFIG}"
    "${PULSAR_FRONTEND_API_HEADERS}"
    "${PULSAR_WEBSOCKET_API_HEADERS}"
    "${CEF_ROOT_DIR}"
)
if(WIN32)
    # libobs's util/threading.h pulls pthread.h on Windows only.
    target_include_directories(pulsar-browser PRIVATE
        "${PULSAR_UPSTREAM_DIR}/deps/w32-pthreads")
endif()

if(WIN32)
    target_compile_options(pulsar-browser PRIVATE $<IF:$<CONFIG:DEBUG>,/MTd,/MT>)
    target_link_options(pulsar-browser PRIVATE /IGNORE:4099)
endif()
if(PULSAR_BROWSER_SHARED_TEXTURE)
    target_compile_definitions(pulsar-browser PRIVATE ENABLE_BROWSER_SHARED_TEXTURE)
endif()

target_link_libraries(pulsar-browser PRIVATE
    "${PULSAR_LIBOBS_LIB}"
    "${PULSAR_FRONTEND_API_LIB}"
    libcef_dll_wrapper
    "${_pulsar_cef_library}"
    nlohmann_json::nlohmann_json
)
if(WIN32)
    target_link_libraries(pulsar-browser PRIVATE d3d11 dxgi Ws2_32)
else()
    find_package(Threads REQUIRED)
    target_link_libraries(pulsar-browser PRIVATE Threads::Threads ${CMAKE_DL_LIBS})
    # libcef.so is staged next to the plugin (POST_BUILD below);
    # $ORIGIN makes the loader find it without LD_LIBRARY_PATH.
    set_target_properties(pulsar-browser PROPERTIES
        BUILD_RPATH "$ORIGIN"
        INSTALL_RPATH "$ORIGIN")
endif()

set_target_properties(pulsar-browser PROPERTIES
    PREFIX ""
    OUTPUT_NAME "pulsar-browser"
    LIBRARY_OUTPUT_DIRECTORY                "${PULSAR_OBS_PLUGINS_DIR}"
    LIBRARY_OUTPUT_DIRECTORY_RELWITHDEBINFO "${PULSAR_OBS_PLUGINS_DIR}"
    LIBRARY_OUTPUT_DIRECTORY_DEBUG          "${PULSAR_OBS_PLUGINS_DIR}"
    LIBRARY_OUTPUT_DIRECTORY_RELEASE        "${PULSAR_OBS_PLUGINS_DIR}"
    RUNTIME_OUTPUT_DIRECTORY                "${PULSAR_OBS_PLUGINS_DIR}"
    RUNTIME_OUTPUT_DIRECTORY_RELWITHDEBINFO "${PULSAR_OBS_PLUGINS_DIR}"
    RUNTIME_OUTPUT_DIRECTORY_DEBUG          "${PULSAR_OBS_PLUGINS_DIR}"
    RUNTIME_OUTPUT_DIRECTORY_RELEASE        "${PULSAR_OBS_PLUGINS_DIR}"
)

# ----------------------------------------------------------------------------
# pulsar-browser-page -- CEF subprocess helper. CEF spawns this
# binary for renderer / GPU subprocesses. Path is set by the plugin
# at CefInitialize via cef_settings_t.browser_subprocess_path.
# WIN32 subsystem + manifest are Windows-only; Linux is a plain
# console executable with main() (obs-browser-page-main.cpp).
# ----------------------------------------------------------------------------
if(WIN32)
    add_executable(pulsar-browser-page WIN32
        browser-app.cpp
        browser-app.hpp
        cef-headers.hpp
        obs-browser-page.manifest
        obs-browser-page/obs-browser-page-main.cpp
    )
else()
    add_executable(pulsar-browser-page
        browser-app.cpp
        browser-app.hpp
        cef-headers.hpp
        obs-browser-page/obs-browser-page-main.cpp
    )
endif()

target_include_directories(pulsar-browser-page PRIVATE
    "${PROJECT_SOURCE_DIR}"
    "${PROJECT_SOURCE_DIR}/deps"
    "${PROJECT_SOURCE_DIR}/obs-browser-page"
    "${CEF_ROOT_DIR}"
)

if(WIN32)
    target_compile_options(pulsar-browser-page PRIVATE $<IF:$<CONFIG:DEBUG>,/MTd,/MT>)
    target_link_options(pulsar-browser-page PRIVATE /IGNORE:4099 /SUBSYSTEM:WINDOWS)
endif()
if(PULSAR_BROWSER_SHARED_TEXTURE)
    target_compile_definitions(pulsar-browser-page PRIVATE ENABLE_BROWSER_SHARED_TEXTURE)
endif()

target_link_libraries(pulsar-browser-page PRIVATE
    libcef_dll_wrapper
    "${_pulsar_cef_library}"
    nlohmann_json::nlohmann_json
)
if(NOT WIN32)
    find_package(Threads REQUIRED)
    target_link_libraries(pulsar-browser-page PRIVATE Threads::Threads ${CMAKE_DL_LIBS})
    set_target_properties(pulsar-browser-page PROPERTIES
        BUILD_RPATH "$ORIGIN"
        INSTALL_RPATH "$ORIGIN")
endif()

# pulsar-browser-page must ship in the SAME directory as
# pulsar-browser (and libcef), not in bin/. Two reasons :
#   1. obs-browser-plugin.cpp::BrowserInit() builds the subprocess
#      path from `obs_get_module_binary_path(pulsar-browser)` which
#      resolves to the obs-plugins directory — if the helper lives
#      anywhere else, CEF's subprocess spawn gets "file not found"
#      and every subprocess (GPU, network, renderer) fails to launch.
#   2. Our CEF copy step lands libcef and the whole CEF runtime
#      payload in the obs-plugins directory. Co-locating the
#      helper there means the loader resolves libcef naturally
#      (Windows DLL search / Linux $ORIGIN rpath) — no extra copy
#      step needed.
# This mirrors upstream OBS Studio layout exactly.
set_target_properties(pulsar-browser-page PROPERTIES
    OUTPUT_NAME "pulsar-browser-page"
    RUNTIME_OUTPUT_DIRECTORY                "${PULSAR_OBS_PLUGINS_DIR}"
    RUNTIME_OUTPUT_DIRECTORY_RELWITHDEBINFO "${PULSAR_OBS_PLUGINS_DIR}"
    RUNTIME_OUTPUT_DIRECTORY_DEBUG          "${PULSAR_OBS_PLUGINS_DIR}"
    RUNTIME_OUTPUT_DIRECTORY_RELEASE        "${PULSAR_OBS_PLUGINS_DIR}"
)

# Own the runtime staging instead of compiling the unused upstream browser
# merely for its POST_BUILD copy. Match the pinned upstream helper's
# exact file list and destinations; no CEF runtime feature is removed.
if(WIN32)
    set(_cef_runtime_files
        "${CEF_ROOT_DIR}/Release/libcef.dll"
        "${CEF_ROOT_DIR}/Release/chrome_elf.dll"
        "${CEF_ROOT_DIR}/Release/libEGL.dll"
        "${CEF_ROOT_DIR}/Release/libGLESv2.dll"
        "${CEF_ROOT_DIR}/Release/v8_context_snapshot.bin"
        "${CEF_ROOT_DIR}/Resources/chrome_100_percent.pak"
        "${CEF_ROOT_DIR}/Resources/chrome_200_percent.pak"
        "${CEF_ROOT_DIR}/Resources/icudtl.dat"
        "${CEF_ROOT_DIR}/Resources/resources.pak"
    )
else()
    # Official CEF Linux minimal distribution layout. chrome-sandbox
    # is staged for completeness; the plugin runs with
    # settings.no_sandbox=true + --no-sandbox (browser-app.cpp), so
    # it needs no setuid bit in the headless service model.
    set(_cef_runtime_files
        "${CEF_ROOT_DIR}/Release/libcef.so"
        "${CEF_ROOT_DIR}/Release/libEGL.so"
        "${CEF_ROOT_DIR}/Release/libGLESv2.so"
        "${CEF_ROOT_DIR}/Release/libvk_swiftshader.so"
        "${CEF_ROOT_DIR}/Release/libvulkan.so.1"
        "${CEF_ROOT_DIR}/Release/vk_swiftshader_icd.json"
        "${CEF_ROOT_DIR}/Release/chrome-sandbox"
        "${CEF_ROOT_DIR}/Release/snapshot_blob.bin"
        "${CEF_ROOT_DIR}/Release/v8_context_snapshot.bin"
        "${CEF_ROOT_DIR}/Resources/chrome_100_percent.pak"
        "${CEF_ROOT_DIR}/Resources/chrome_200_percent.pak"
        "${CEF_ROOT_DIR}/Resources/icudtl.dat"
        "${CEF_ROOT_DIR}/Resources/resources.pak"
    )
endif()
add_custom_command(TARGET pulsar-browser POST_BUILD
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${PULSAR_OBS_PLUGINS_DIR}"
    COMMAND "${CMAKE_COMMAND}" -E copy_if_different ${_cef_runtime_files} "${PULSAR_OBS_PLUGINS_DIR}"
    COMMAND "${CMAKE_COMMAND}" -E copy_directory
            "${CEF_ROOT_DIR}/Resources/locales" "${PULSAR_OBS_PLUGINS_DIR}/locales"
    COMMENT "Stage the complete pinned CEF runtime for pulsar-browser"
    VERBATIM
)
