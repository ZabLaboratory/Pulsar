# Iteration 5 (Linux socle, F1 presentation): windowed EGL present
# probe against the real fork libobs/libobs-opengl under Xvfb.
# Linux only (Windows presentation is the D3D11 queue, patch 0065,
# qualified by tests/program-display-144 on the PC); registered only
# when the fork build is present, loudly skipped otherwise -- same
# discipline as encoder-roi-probe.
cmake_minimum_required(VERSION 3.28)
if(WIN32)
  return()
endif()
if(NOT DEFINED PULSAR_UPSTREAM_DIR OR NOT DEFINED PULSAR_UPSTREAM_BUILD_DIR)
  message(WARNING "program-present-linux-probe skipped: fork dirs not set")
  return()
endif()
set(_libobs "${PULSAR_UPSTREAM_BUILD_DIR}/libobs/libobs.so")
set(_rundir_lib "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${CMAKE_BUILD_TYPE}/lib/x86_64-linux-gnu")
set(_libobs_data "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${CMAKE_BUILD_TYPE}/share/obs/libobs/")  # trailing slash: check_path concatenates
if(NOT EXISTS "${_libobs}")
  message(WARNING "program-present-linux-probe skipped: ${_libobs} not found (fork not built)")
  return()
endif()
find_package(X11 REQUIRED)
add_executable(program-present-linux-probe program-present-linux-probe.c)
target_include_directories(program-present-linux-probe PRIVATE
  "${PULSAR_UPSTREAM_DIR}/libobs"
  "${PULSAR_UPSTREAM_BUILD_DIR}/libobs"
  "${PULSAR_UPSTREAM_BUILD_DIR}/config")
target_link_libraries(program-present-linux-probe PRIVATE "${_libobs}" X11::X11 ${CMAKE_DL_LIBS})
set_target_properties(program-present-linux-probe PROPERTIES
  BUILD_RPATH "${PULSAR_UPSTREAM_BUILD_DIR}/libobs;${_rundir_lib}")
# obs_reset_video dlopens libobs-opengl.so by name: the rundir lib dir
# (with the unversioned symlink) must be on the loader path, and an X
# display must exist (xvfb-run, llvmpipe).
find_program(_xvfb_run xvfb-run)
if(_xvfb_run)
  add_test(NAME program-present-linux-probe
    COMMAND "${_xvfb_run}" -a $<TARGET_FILE:program-present-linux-probe> 3 "${_libobs_data}")
else()
  add_test(NAME program-present-linux-probe COMMAND program-present-linux-probe 3 "${_libobs_data}")
endif()
set_tests_properties(program-present-linux-probe PROPERTIES
  LABELS "integration"
  ENVIRONMENT "LD_LIBRARY_PATH=${_rundir_lib}:${PULSAR_UPSTREAM_BUILD_DIR}/libobs")
