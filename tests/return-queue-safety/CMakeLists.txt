cmake_minimum_required(VERSION 3.28)
if(CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_SOURCE_DIR)
  project(return_queue_runtime LANGUAGES C)
  enable_testing()
endif()
if(NOT DEFINED OBS_SOURCE_DIR)
  set(OBS_SOURCE_DIR "${PULSAR_UPSTREAM_DIR}")
endif()
if(NOT EXISTS "${OBS_SOURCE_DIR}/shared/obs-shared-memory-queue/shared-memory-queue.c")
  message(WARNING "return-queue-safety skipped: ${OBS_SOURCE_DIR}/shared/obs-shared-memory-queue not found (patched fork checkout absent)")
  return()
endif()
add_executable(return-queue-runtime queue-runtime-test.c
  "${OBS_SOURCE_DIR}/shared/obs-shared-memory-queue/shared-memory-queue.c"
  "${OBS_SOURCE_DIR}/shared/obs-tiny-nv12-scale/tiny-nv12-scale.c")
target_include_directories(return-queue-runtime PRIVATE
  "${OBS_SOURCE_DIR}/shared/obs-shared-memory-queue"
  "${OBS_SOURCE_DIR}/shared/obs-tiny-nv12-scale")
if(MSVC)
  target_compile_options(return-queue-runtime PRIVATE /UNDEBUG)
else()
  find_package(Threads REQUIRED)
  target_link_libraries(return-queue-runtime PRIVATE Threads::Threads)
  target_compile_options(return-queue-runtime PRIVATE -UNDEBUG -Wall -Wextra)
endif()
set_property(TARGET return-queue-runtime PROPERTY C_STANDARD 11)
set_target_properties(return-queue-runtime PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/tests/nv-probe")
add_test(NAME return-queue-runtime COMMAND return-queue-runtime)
set_tests_properties(return-queue-runtime PROPERTIES TIMEOUT 30)

# Orphan cleanup (patch 0069): SIGKILLed writer reclaim, live writer
# never stolen, semaphore-only orphan, explicit sweep.  POSIX only --
# Windows mappings die with their handles, there is nothing to sweep.
if(NOT WIN32)
  add_executable(return-queue-orphan orphan-queue-test.c
    "${OBS_SOURCE_DIR}/shared/obs-shared-memory-queue/shared-memory-queue.c"
    "${OBS_SOURCE_DIR}/shared/obs-tiny-nv12-scale/tiny-nv12-scale.c")
  target_include_directories(return-queue-orphan PRIVATE
    "${OBS_SOURCE_DIR}/shared/obs-shared-memory-queue"
    "${OBS_SOURCE_DIR}/shared/obs-tiny-nv12-scale")
  target_link_libraries(return-queue-orphan PRIVATE Threads::Threads)
  target_compile_options(return-queue-orphan PRIVATE -UNDEBUG -Wall -Wextra)
  set_property(TARGET return-queue-orphan PROPERTY C_STANDARD 11)
  set_target_properties(return-queue-orphan PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/tests/nv-probe")
  add_test(NAME return-queue-orphan COMMAND return-queue-orphan)
  set_tests_properties(return-queue-orphan PROPERTIES TIMEOUT 30)
endif()

if(WIN32 AND DEFINED PULSAR_UPSTREAM_BUILD_DIR)
  add_executable(video-content-runtime video-content-test.c)
  target_include_directories(video-content-runtime PRIVATE "${OBS_SOURCE_DIR}/libobs" "${PULSAR_UPSTREAM_BUILD_DIR}/config")
  target_link_libraries(video-content-runtime PRIVATE "${PULSAR_UPSTREAM_BUILD_DIR}/libobs/$<CONFIG>/obs.lib")
  target_compile_options(video-content-runtime PRIVATE /UNDEBUG)
  set_target_properties(video-content-runtime PROPERTIES C_STANDARD 11
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/tests/nv-probe")
  add_test(NAME video-content-runtime COMMAND video-content-runtime)
  set_tests_properties(video-content-runtime PROPERTIES TIMEOUT 15
    ENVIRONMENT_MODIFICATION "PATH=path_list_prepend:${PULSAR_UPSTREAM_BUILD_DIR}/rundir/$<CONFIG>/bin/64bit")
endif()
