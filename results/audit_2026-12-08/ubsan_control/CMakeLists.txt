cmake_minimum_required(VERSION 3.20)
project(UBSanNegativeControl LANGUAGES CXX)

# Deliberate UB: isolate from the production build and test suite.
add_executable(ubsan_control ../ubsan_control.cpp)
target_compile_options(ubsan_control PRIVATE
    -std=c++20 -O3 -march=native -Wall -Wextra -Wpedantic -Werror
    -fsanitize=address,undefined -fno-omit-frame-pointer)
target_link_options(ubsan_control PRIVATE -fsanitize=address,undefined)
enable_testing()
add_test(NAME ubsan_control COMMAND ubsan_control)
