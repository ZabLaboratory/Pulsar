# pulsar-websocket -- vendor fork of obsproject/obs-websocket v5.7.3.
#
# Phase 4d build wiring. Compiles every .cpp under src/ (forms/ was
# dropped in Phase 4c, see README.md), links against the libobs +
# obs-frontend-api that upstream produced under
# upstream/build_x64/, plus Qt6 Core/Network and the header-only
# deps (Asio, websocketpp, nlohmann_json) staged by upstream's
# windows-x64 preset under upstream/.deps/.
#
# Output: obs-websocket.dll dropped into
#   upstream/build_x64/rundir/RelWithDebInfo/obs-plugins/64bit/
# so libobs's default module path (../../obs-plugins/64bit/ relative
# to bin/64bit/) picks it up at obs_load_all_modules() time.

cmake_minimum_required(VERSION 3.28)
project(pulsar-websocket VERSION 5.7.3 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# --- Resolve upstream paths -------------------------------------------------
# E1 (Linux): same platform rules as pulsar-headless -- a caller may
# override PULSAR_UPSTREAM_DIR / PULSAR_UPSTREAM_BUILD_DIR; the default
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

set(PULSAR_LIBOBS_HEADERS  "${PULSAR_UPSTREAM_DIR}/libobs")
set(PULSAR_LIBOBS_BUILD    "${PULSAR_UPSTREAM_BUILD_DIR}/libobs")
set(PULSAR_LIBOBS_CONFIG   "${PULSAR_UPSTREAM_BUILD_DIR}/config")
if(WIN32)
    set(PULSAR_LIBOBS_LIB      "${PULSAR_LIBOBS_BUILD}/RelWithDebInfo/obs.lib")
else()
    set(PULSAR_LIBOBS_LIB      "${PULSAR_LIBOBS_BUILD}/libobs.so")
endif()

set(PULSAR_FRONTEND_HEADERS "${PULSAR_UPSTREAM_DIR}/frontend/api")
set(PULSAR_FRONTEND_BUILD   "${PULSAR_UPSTREAM_BUILD_DIR}/frontend/api")
if(WIN32)
    set(PULSAR_FRONTEND_LIB     "${PULSAR_FRONTEND_BUILD}/RelWithDebInfo/obs-frontend-api.lib")
else()
    set(PULSAR_FRONTEND_LIB     "${PULSAR_FRONTEND_BUILD}/libobs-frontend-api.so")
endif()

if(NOT EXISTS "${PULSAR_LIBOBS_LIB}")
    message(FATAL_ERROR
        "libobs library not found at ${PULSAR_LIBOBS_LIB}. "
        "Build upstream first via scripts/build-win.ps1 -Stage build (Windows) or "
        "scripts/build-linux-fork.sh (Linux).")
endif()

if(NOT EXISTS "${PULSAR_FRONTEND_LIB}")
    message(FATAL_ERROR
        "obs-frontend-api library not found at ${PULSAR_FRONTEND_LIB}. "
        "Build upstream first.")
endif()

# --- Locate obs-deps (header-only Asio/Websocketpp + nlohmann_json) ---------
# E1 (Linux): Asio, websocketpp and nlohmann_json come from the system
# packages (libasio-dev, libwebsocketpp-dev, nlohmann-json3-dev, step-1
# dependencies) -- /usr/include is already on the default search path,
# so no obs-deps directory is needed at all.

if(WIN32)
    file(GLOB _deps_dirs LIST_DIRECTORIES true
         "${PULSAR_UPSTREAM_DIR}/.deps/obs-deps-*-x64")
    list(FILTER _deps_dirs EXCLUDE REGEX "obs-deps-qt6-")
    list(GET _deps_dirs 0 PULSAR_OBS_DEPS)

    if(NOT EXISTS "${PULSAR_OBS_DEPS}/include/asio.hpp")
        message(FATAL_ERROR
            "obs-deps not found at ${PULSAR_OBS_DEPS}. "
            "Run scripts/build-win.ps1 -Stage configure first.")
    endif()
endif()

# --- Locate Qt6 -------------------------------------------------------------

if(WIN32)
    file(GLOB _qt6_dirs LIST_DIRECTORIES true
         "${PULSAR_UPSTREAM_DIR}/.deps/obs-deps-qt6-*-x64")
    list(GET _qt6_dirs 0 PULSAR_QT6_ROOT)

    list(APPEND CMAKE_PREFIX_PATH "${PULSAR_QT6_ROOT}" "${PULSAR_OBS_DEPS}")
endif()

# Upstream's source pulls in Qt Widgets + Gui types beyond just
# Core/Network -- screenshot helpers (QImageWriter, QGuiApplication),
# Platform.h (QSystemTrayIcon), and a QMainWindow cast in
# RequestHandler_Config. The widgets are never instantiated at
# runtime in headless mode (no menu, no UI requests), but the
# headers must compile. Link them; the Qt6 Widgets/Gui DLLs are
# already staged in the rundir by Phase 4b.
find_package(Qt6 REQUIRED COMPONENTS Core Gui Widgets Network)
find_package(nlohmann_json 3.11 REQUIRED)

# --- Plugin module ----------------------------------------------------------

# Every .cpp/.h under src/. forms/ was dropped in Phase 4c so the
# glob excludes it implicitly (the directory does not exist).
file(GLOB_RECURSE _pulsar_ws_sources CONFIGURE_DEPENDS
     "${PROJECT_SOURCE_DIR}/src/*.cpp"
     "${PROJECT_SOURCE_DIR}/src/*.h")

add_library(pulsar-websocket MODULE ${_pulsar_ws_sources})

# This template-heavy header is common to the request handlers. Parse it once
# per configuration instead of once per translation unit. No project header,
# Qt/Windows include ordering or per-source feature macro is forced into PCH.
target_precompile_headers(pulsar-websocket PRIVATE <nlohmann/json.hpp>)

set_target_properties(pulsar-websocket PROPERTIES
    OUTPUT_NAME "obs-websocket"   # match upstream so v5 client tooling
                                  # sees the same module name
    PREFIX ""
    AUTOMOC ON
)

# Generated plugin-macros header carries OBS_WEBSOCKET_VERSION etc.
configure_file(
    "${PROJECT_SOURCE_DIR}/src/plugin-macros.h.in"
    "${CMAKE_CURRENT_BINARY_DIR}/plugin-macros.generated.h")
target_sources(pulsar-websocket PRIVATE
    "${CMAKE_CURRENT_BINARY_DIR}/plugin-macros.generated.h")

# Plugin-macros.h.in expects OBS_WEBSOCKET_RPC_VERSION too -- mirror
# upstream's CMakeLists definitions so the generated header populates.
target_compile_definitions(pulsar-websocket PRIVATE
    ASIO_STANDALONE
    _WEBSOCKETPP_CPP11_STL_
    "$<$<PLATFORM_ID:Windows>:_WIN32_WINNT=0x0603>"
)
set(OBS_WEBSOCKET_RPC_VERSION 1)
set(obs-websocket_VERSION ${PROJECT_VERSION})

# Re-run configure_file now that the version vars are set so the
# generated header has them substituted.
configure_file(
    "${PROJECT_SOURCE_DIR}/src/plugin-macros.h.in"
    "${CMAKE_CURRENT_BINARY_DIR}/plugin-macros.generated.h" @ONLY)

if(MSVC)
    target_compile_options(pulsar-websocket PRIVATE
        /wd4267   # size_t conversion warnings inside websocketpp
        /wd4996   # deprecated function warnings in Qt + Asio
    )
endif()

target_include_directories(pulsar-websocket PRIVATE
    "${CMAKE_CURRENT_BINARY_DIR}"        # plugin-macros.generated.h
    "${PROJECT_SOURCE_DIR}/src"
    "${PROJECT_SOURCE_DIR}/lib"
    # pulsar-stream-egress.h -- the v5 stream-egress gate, shared verbatim with
    # pulsar-frontend-stub (header-only). Both link units enforce the SAME
    # predicate: the configuration seam here, the start seam in the stub. Not a
    # link dependency on the stub, which is a static lib inside pulsar-headless.
    "${PROJECT_SOURCE_DIR}/../pulsar-frontend-stub/include"
    "${PULSAR_LIBOBS_HEADERS}"
    "${PULSAR_LIBOBS_BUILD}"
    "${PULSAR_LIBOBS_CONFIG}"
    "${PULSAR_FRONTEND_HEADERS}"
    "${PULSAR_FRONTEND_BUILD}"
    # E1 (Linux): system Asio/websocketpp live in /usr/include; on Windows
    # they come from obs-deps.
    "$<$<PLATFORM_ID:Windows>:${PULSAR_OBS_DEPS}/include>"
)

target_link_libraries(pulsar-websocket PRIVATE
    "${PULSAR_LIBOBS_LIB}"
    "${PULSAR_FRONTEND_LIB}"
    Qt6::Core
    Qt6::Gui
    Qt6::Widgets
    Qt6::Network
    nlohmann_json::nlohmann_json
)

# Drop the module into the rundir so libobs's default module path
# picks it up. Windows: obs-plugins/64bit/ relative to bin/64bit/.
# E1 (Linux): lib/x86_64-linux-gnu/obs-plugins/ relative to the rundir
# root -- OBS_PLUGIN_PATH in the fork's build_ubuntu/config/obsconfig.h,
# reached as ../lib/.../obs-plugins from bin/64bit/ by
# obs-nix.c:add_default_module_paths().
if(WIN32)
    set(_rundir_plugins
        "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/RelWithDebInfo/obs-plugins/64bit")
else()
    set(_rundir_plugins
        "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${PULSAR_RUNDIR_CONFIG}/lib/x86_64-linux-gnu/obs-plugins")
endif()

set_target_properties(pulsar-websocket PROPERTIES
    LIBRARY_OUTPUT_DIRECTORY                "${_rundir_plugins}"
    LIBRARY_OUTPUT_DIRECTORY_RELWITHDEBINFO "${_rundir_plugins}"
    LIBRARY_OUTPUT_DIRECTORY_DEBUG          "${_rundir_plugins}"
    RUNTIME_OUTPUT_DIRECTORY                "${_rundir_plugins}"
    RUNTIME_OUTPUT_DIRECTORY_RELWITHDEBINFO "${_rundir_plugins}"
    RUNTIME_OUTPUT_DIRECTORY_DEBUG          "${_rundir_plugins}"
)

# Stage the locale data so obs_module_text() resolves at runtime.
if(WIN32)
    set(_rundir_data
        "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/RelWithDebInfo/data/obs-plugins/obs-websocket")
else()
    set(_rundir_data
        "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${PULSAR_RUNDIR_CONFIG}/share/obs/obs-plugins/obs-websocket")
endif()
add_custom_command(TARGET pulsar-websocket POST_BUILD
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${_rundir_data}/locale"
    COMMAND "${CMAKE_COMMAND}" -E copy_if_different
            "${PROJECT_SOURCE_DIR}/data/locale/en-US.ini"
            "${_rundir_data}/locale/en-US.ini")
