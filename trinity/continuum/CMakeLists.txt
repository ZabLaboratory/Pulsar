# Continuum — standalone build, intentionally NOT wired into the Pulsar
# root build yet (isolation: cannot break Windows or the Linux socle; the
# engine plugin in plugins/pulsar-continuum has its own CMakeLists and is
# loaded by libobs as a module, enabled only via PULSAR_CONTINUUM_SOCKET).
#   cmake -S trinity/continuum -B build-continuum && cmake --build build-continuum
#   ctest --test-dir build-continuum --output-on-failure
cmake_minimum_required(VERSION 3.16)
project(continuum CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
add_library(continuum src/continuum.cpp)
target_include_directories(continuum PUBLIC include)
add_executable(continuum_tool tools/continuum_tool.cpp)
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
