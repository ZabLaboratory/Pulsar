# Iteration 4 (Linux socle, D2/ROI + D5/IDR): ROI + keyframe-request
# calls against the real fork libobs and its obs-x264 module. Linux
# only for now (the Windows build links libobs differently and this
# probe's module path is the Linux rundir layout); registered only
# when the fork build is present, loudly skipped otherwise -- same
# discipline as equal-view-swap.
cmake_minimum_required(VERSION 3.28)
if(WIN32)
  return()
endif()
if(NOT DEFINED PULSAR_UPSTREAM_DIR OR NOT DEFINED PULSAR_UPSTREAM_BUILD_DIR)
  message(WARNING "encoder-roi-probe skipped: fork dirs not set")
  return()
endif()
set(_libobs "${PULSAR_UPSTREAM_BUILD_DIR}/libobs/libobs.so")
set(_plugins "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${CMAKE_BUILD_TYPE}/lib/x86_64-linux-gnu/obs-plugins")
if(NOT EXISTS "${_libobs}")
  message(WARNING "encoder-roi-probe skipped: ${_libobs} not found (fork not built)")
  return()
endif()
add_executable(encoder-roi-probe encoder-roi-probe.c)
target_include_directories(encoder-roi-probe PRIVATE
  "${PULSAR_UPSTREAM_DIR}/libobs"
  "${PULSAR_UPSTREAM_BUILD_DIR}/libobs"
  "${PULSAR_UPSTREAM_BUILD_DIR}/config")
target_link_libraries(encoder-roi-probe PRIVATE "${_libobs}")
set_target_properties(encoder-roi-probe PROPERTIES
  BUILD_RPATH "${PULSAR_UPSTREAM_BUILD_DIR}/libobs;${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${CMAKE_BUILD_TYPE}/lib/x86_64-linux-gnu")
# obs_startup needs an X display on Linux; xvfb-run provides a
# throwaway one (llvmpipe), same discipline as run-probes.sh.
find_program(_xvfb_run xvfb-run)
if(_xvfb_run)
  add_test(NAME encoder-roi-probe
    COMMAND "${_xvfb_run}" -a $<TARGET_FILE:encoder-roi-probe> "${_plugins}")
else()
  add_test(NAME encoder-roi-probe COMMAND encoder-roi-probe "${_plugins}")
endif()
set_tests_properties(encoder-roi-probe PROPERTIES LABELS "integration")
