cmake_minimum_required(VERSION 3.28)
project(pulsar-capture-effects LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
# A2 (Linux, iteration 3): upstream location and library names are
# platform-named; Windows values are unchanged.
if(DEFINED PULSAR_UPSTREAM_DIR)
  set(_pulsar_capture_headers_default "${PULSAR_UPSTREAM_DIR}/libobs")
else()
  set(_pulsar_capture_headers_default "${CMAKE_CURRENT_SOURCE_DIR}/../../upstream/libobs")
endif()
set(PULSAR_OBS_HEADERS "${_pulsar_capture_headers_default}" CACHE PATH "libobs source headers")
if(NOT DEFINED PULSAR_UPSTREAM_BUILD_DIR)
  if(WIN32)
    set(PULSAR_UPSTREAM_BUILD_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../upstream/build_x64")
  else()
    set(PULSAR_UPSTREAM_BUILD_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../upstream/build_ubuntu")
  endif()
endif()
if(WIN32)
  set(PULSAR_LIBOBS_LIB "${PULSAR_UPSTREAM_BUILD_DIR}/libobs/RelWithDebInfo/obs.lib")
  set(PULSAR_OBS_PLUGINS_DIR "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/RelWithDebInfo/obs-plugins/64bit")
else()
  set(PULSAR_LIBOBS_LIB "${PULSAR_UPSTREAM_BUILD_DIR}/libobs/libobs.so")
  set(_pulsar_rundir_config "${CMAKE_BUILD_TYPE}")
  if(NOT _pulsar_rundir_config)
    set(_pulsar_rundir_config "Debug")
  endif()
  set(PULSAR_OBS_PLUGINS_DIR "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${_pulsar_rundir_config}/lib/x86_64-linux-gnu/obs-plugins")
endif()
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/src/capture-effects.effect" CAPTURE_EFFECT_SOURCE)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/capture-effects.effect")
configure_file(src/effect-source.hpp.in generated/effect-source.hpp @ONLY)
add_library(pulsar-capture-effects MODULE
  src/capture-effects.cpp
  src/group-composition.cpp
  src/group-composition-world-source.cpp
  src/group-composition-plan.cpp
  src/group-composition-source-validation.cpp)
target_include_directories(pulsar-capture-effects PRIVATE "${PULSAR_OBS_HEADERS}" "${PULSAR_UPSTREAM_BUILD_DIR}/config" "${PULSAR_UPSTREAM_BUILD_DIR}/libobs" "${CMAKE_CURRENT_BINARY_DIR}/generated" "${CMAKE_CURRENT_SOURCE_DIR}/../pulsar-websocket/lib")
target_link_libraries(pulsar-capture-effects PRIVATE "${PULSAR_LIBOBS_LIB}")
set_target_properties(pulsar-capture-effects PROPERTIES PREFIX "")
# Private integration-probe helper. This is excluded from normal builds and
# exercises source_remove on OBS' graphics task and after video shutdown.
add_library(group-composition-graphics-remove-helper MODULE EXCLUDE_FROM_ALL
  tests/group-composition-graphics-remove-helper.cpp)
target_include_directories(group-composition-graphics-remove-helper PRIVATE
  "${PULSAR_OBS_HEADERS}"
  "${PULSAR_UPSTREAM_BUILD_DIR}/config"
  "${PULSAR_UPSTREAM_BUILD_DIR}/libobs"
  "${CMAKE_CURRENT_SOURCE_DIR}/../pulsar-websocket/lib")
target_link_libraries(group-composition-graphics-remove-helper PRIVATE
  "${PULSAR_LIBOBS_LIB}")
set_target_properties(group-composition-graphics-remove-helper PROPERTIES PREFIX "")
set_target_properties(group-composition-graphics-remove-helper PROPERTIES
  OUTPUT_NAME "z-group-composition-shutdown-test-helper")
if(NOT CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
  if(WIN32)
    set_target_properties(pulsar-capture-effects PROPERTIES
      LIBRARY_OUTPUT_DIRECTORY_RELWITHDEBINFO "${PULSAR_OBS_PLUGINS_DIR}"
      RUNTIME_OUTPUT_DIRECTORY_RELWITHDEBINFO "${PULSAR_OBS_PLUGINS_DIR}")
  else()
    set_target_properties(pulsar-capture-effects PROPERTIES
      LIBRARY_OUTPUT_DIRECTORY "${PULSAR_OBS_PLUGINS_DIR}"
      LIBRARY_OUTPUT_DIRECTORY_DEBUG "${PULSAR_OBS_PLUGINS_DIR}"
      LIBRARY_OUTPUT_DIRECTORY_RELWITHDEBINFO "${PULSAR_OBS_PLUGINS_DIR}"
      RUNTIME_OUTPUT_DIRECTORY "${PULSAR_OBS_PLUGINS_DIR}"
      RUNTIME_OUTPUT_DIRECTORY_DEBUG "${PULSAR_OBS_PLUGINS_DIR}"
      RUNTIME_OUTPUT_DIRECTORY_RELWITHDEBINFO "${PULSAR_OBS_PLUGINS_DIR}")
  endif()
endif()
