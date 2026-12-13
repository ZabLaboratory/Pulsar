cmake_minimum_required(VERSION 3.16)
project(continuum CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
add_library(continuum STATIC src/continuum.cpp)
set_target_properties(continuum PROPERTIES POSITION_INDEPENDENT_CODE ON)
if(WIN32)
  target_compile_definitions(continuum PRIVATE NOMINMAX)
endif()
target_include_directories(continuum PUBLIC include)
add_executable(continuum_tool tools/continuum_tool.cpp tools/salvage.cpp
    tools/timeline.cpp tools/timeline_session.cpp)
target_link_libraries(continuum_tool continuum)
if(NOT WIN32)
  # Writer daemon: Unix-socket ingestion (POSIX). The journal library
  # itself is Windows-portable; the writer transport on Windows is a
  # named-pipe port still to do (documented, not faked).
  add_executable(continuum_writer tools/continuum_writer.cpp)
  target_link_libraries(continuum_writer continuum)
endif()
enable_testing()
add_executable(continuum_tests tests/continuum_tests.cpp)
target_link_libraries(continuum_tests continuum)
add_test(NAME continuum_tests COMMAND continuum_tests)
add_test(NAME continuum_read_only COMMAND "${CMAKE_COMMAND}"
  "-DTOOL=$<TARGET_FILE:continuum_tool>" -P "${CMAKE_CURRENT_SOURCE_DIR}/tests/read_only.cmake")
find_program(CONTINUUM_TEST_PYTHON NAMES python python3)
if(CONTINUUM_TEST_PYTHON)
  if(CMAKE_PROJECT_NAME STREQUAL "PulsarTrinity")
    set(continuum_cell_arg "$<TARGET_FILE:pulsar-cell>")
  endif()
  add_test(NAME continuum_timeline COMMAND "${CONTINUUM_TEST_PYTHON}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/tests/timeline.py" "$<TARGET_FILE:continuum_tool>")
  set_tests_properties(continuum_timeline PROPERTIES TIMEOUT 45)
  add_test(NAME continuum_salvage COMMAND "${CONTINUUM_TEST_PYTHON}" -B
    "${CMAKE_CURRENT_SOURCE_DIR}/tests/salvage.py" "$<TARGET_FILE:continuum_tool>"
    ${continuum_cell_arg})
  set_tests_properties(continuum_salvage PROPERTIES TIMEOUT 60)
endif()
