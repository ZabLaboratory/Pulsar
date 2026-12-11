cmake_minimum_required(VERSION 3.28)
project(pulsar-camera-effects LANGUAGES CXX)

# A2 (Linux, iteration 3): upstream location and library names are
# platform-named; Windows values are unchanged.
if(DEFINED PULSAR_UPSTREAM_DIR)
  set(_pulsar_camera_headers_default "${PULSAR_UPSTREAM_DIR}/libobs")
else()
  set(_pulsar_camera_headers_default "${CMAKE_CURRENT_SOURCE_DIR}/../../upstream/libobs")
endif()
set(PULSAR_CAMERA_LIBOBS_DIR "${_pulsar_camera_headers_default}" CACHE PATH "libobs source headers")
if(NOT DEFINED PULSAR_UPSTREAM_BUILD_DIR)
  if(WIN32)
    set(PULSAR_UPSTREAM_BUILD_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../upstream/build_x64")
  else()
    set(PULSAR_UPSTREAM_BUILD_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../upstream/build_ubuntu")
  endif()
endif()
if(WIN32)
  set(PULSAR_LIBOBS_LIB "${PULSAR_UPSTREAM_BUILD_DIR}/libobs/RelWithDebInfo/obs.lib")
else()
  set(PULSAR_LIBOBS_LIB "${PULSAR_UPSTREAM_BUILD_DIR}/libobs/libobs.so")
  set(_pulsar_rundir_config "${CMAKE_BUILD_TYPE}")
  if(NOT _pulsar_rundir_config)
    set(_pulsar_rundir_config "Debug")
  endif()
endif()
add_library(pulsar-camera-effects MODULE camera-effects.cpp)
target_compile_features(pulsar-camera-effects PRIVATE cxx_std_17)
target_include_directories(pulsar-camera-effects PRIVATE
  "${PULSAR_CAMERA_LIBOBS_DIR}"
  "${PULSAR_UPSTREAM_BUILD_DIR}/libobs"
  "${PULSAR_UPSTREAM_BUILD_DIR}/config")
target_link_libraries(pulsar-camera-effects PRIVATE "${PULSAR_LIBOBS_LIB}")
if(WIN32)
  set_target_properties(pulsar-camera-effects PROPERTIES PREFIX ""
    LIBRARY_OUTPUT_DIRECTORY_RELWITHDEBINFO "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/RelWithDebInfo/obs-plugins/64bit"
    RUNTIME_OUTPUT_DIRECTORY_RELWITHDEBINFO "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/RelWithDebInfo/obs-plugins/64bit")
else()
  set(_pulsar_plugins_dir "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${_pulsar_rundir_config}/lib/x86_64-linux-gnu/obs-plugins")
  set_target_properties(pulsar-camera-effects PROPERTIES PREFIX ""
    LIBRARY_OUTPUT_DIRECTORY "${_pulsar_plugins_dir}"
    LIBRARY_OUTPUT_DIRECTORY_DEBUG "${_pulsar_plugins_dir}"
    LIBRARY_OUTPUT_DIRECTORY_RELWITHDEBINFO "${_pulsar_plugins_dir}"
    RUNTIME_OUTPUT_DIRECTORY "${_pulsar_plugins_dir}"
    RUNTIME_OUTPUT_DIRECTORY_DEBUG "${_pulsar_plugins_dir}"
    RUNTIME_OUTPUT_DIRECTORY_RELWITHDEBINFO "${_pulsar_plugins_dir}")
endif()
