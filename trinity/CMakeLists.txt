cmake_minimum_required(VERSION 3.28)
project(PulsarTrinity LANGUAGES CXX)
enable_testing()
find_program(GO_EXECUTABLE go REQUIRED)
if(NOT PULSAR_UPSTREAM_BUILD_DIR)
    set(trinity_bin "${CMAKE_CURRENT_BINARY_DIR}/bin")
elseif(WIN32)
    set(trinity_bin "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/RelWithDebInfo/bin/64bit")
else()
    set(trinity_config "${CMAKE_BUILD_TYPE}")
    if(NOT trinity_config)
        set(trinity_config Debug)
    endif()
    set(trinity_bin "${PULSAR_UPSTREAM_BUILD_DIR}/rundir/${trinity_config}/bin")
endif()

add_subdirectory(continuum)
add_custom_target(pulsar-trinity ALL)
foreach(tool continuum_tool continuum_writer)
    if(TARGET ${tool})
        set_target_properties(${tool} PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${trinity_bin}/$<0:>")
        add_dependencies(pulsar-trinity ${tool})
    endif()
endforeach()
if(WIN32 AND PULSAR_UPSTREAM_BUILD_DIR)
    set_target_properties(continuum_tests PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/tests/nv-probe")
endif()
add_dependencies(pulsar-trinity continuum_tests)

# Go tracks source and module changes in its own build cache. Never depend on
# a shell, GOPATH install, a running service or a writable module manifest.
foreach(name concordia theseus)
    set(binary "${trinity_bin}/pulsar-${name}${CMAKE_EXECUTABLE_SUFFIX}")
    add_custom_target(pulsar-${name}
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${trinity_bin}"
        COMMAND "${GO_EXECUTABLE}" build -mod=readonly -trimpath -buildvcs=false -o "${binary}" "./${name}"
        BYPRODUCTS "${binary}"
        WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}" VERBATIM)
    add_dependencies(pulsar-trinity pulsar-${name})
    add_test(NAME trinity-${name}
        COMMAND "${GO_EXECUTABLE}" test -mod=readonly -count=1 "./${name}"
        WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")
    set_tests_properties(trinity-${name} PROPERTIES TIMEOUT 180 LABELS trinity)
endforeach()
