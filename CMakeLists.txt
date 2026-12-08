cmake_minimum_required(VERSION 3.20)
project(specialbot VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

option(SPECIALBOT_NATIVE "Tune code generation for the build host" ON)
option(SPECIALBOT_ASAN_UBSAN "Enable address and undefined behavior sanitizers" OFF)
option(SPECIALBOT_TSAN "Enable thread sanitizer" OFF)
if(SPECIALBOT_ASAN_UBSAN AND SPECIALBOT_TSAN)
    message(FATAL_ERROR "ASan and TSan require separate builds")
endif()
if(NOT CMAKE_CXX_COMPILER_ID MATCHES "Clang|GNU")
    message(FATAL_ERROR "Sprint 1 requires GCC or Clang")
endif()

add_library(specialbot INTERFACE)
target_include_directories(specialbot INTERFACE include)
target_compile_options(specialbot INTERFACE -O3 -Wall -Wextra -Wpedantic -Werror)
if(SPECIALBOT_NATIVE)
    target_compile_options(specialbot INTERFACE -march=native)
endif()
if(SPECIALBOT_ASAN_UBSAN)
    target_compile_options(specialbot INTERFACE -fsanitize=address,undefined
                           -fno-sanitize-recover=all -fno-omit-frame-pointer)
    target_link_options(specialbot INTERFACE -fsanitize=address,undefined)
elseif(SPECIALBOT_TSAN)
    target_compile_options(specialbot INTERFACE -fsanitize=thread -fno-omit-frame-pointer)
    target_link_options(specialbot INTERFACE -fsanitize=thread)
endif()

find_package(Threads REQUIRED)
add_library(catch2_main STATIC third_party/catch2/catch_amalgamated.cpp)
target_include_directories(catch2_main PUBLIC third_party/catch2)
# Strict project warnings apply to our code; the pinned upstream runner is separate.
add_executable(specialbot_tests tests/l2_book_tests.cpp tests/spsc_tests.cpp
               tests/allocation_tests.cpp tests/pipeline_tests.cpp
               tests/snapshot_coverage_tests.cpp tests/feed_channel_tests.cpp
               tests/recovering_book_tests.cpp tests/recovery_adversarial_tests.cpp)
target_link_libraries(specialbot_tests PRIVATE specialbot catch2_main Threads::Threads)

enable_testing()
add_test(NAME specialbot_tests COMMAND specialbot_tests)
set_tests_properties(specialbot_tests PROPERTIES TIMEOUT 120)

if(SPECIALBOT_ASAN_UBSAN)
    # Intentional UB runs in its own process. CTest passes only if the wrapper
    # observes the expected sanitizer diagnostic AND a failing process result.
    add_executable(ubsan_negative_control tests/ubsan_negative_control.cpp)
    target_link_libraries(ubsan_negative_control PRIVATE specialbot)
    add_test(NAME sanitizer_negative_control
        COMMAND ${CMAKE_COMMAND}
                -DCONTROL_EXECUTABLE=$<TARGET_FILE:ubsan_negative_control>
                -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/CheckUbsanGate.cmake)
    set_tests_properties(sanitizer_negative_control PROPERTIES TIMEOUT 30)
endif()

add_executable(latency_bench benchmarks/latency_bench.cpp)
target_link_libraries(latency_bench PRIVATE specialbot Threads::Threads)
