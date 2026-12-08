if(NOT DEFINED CONTROL_EXECUTABLE OR NOT EXISTS "${CONTROL_EXECUTABLE}")
    message(FATAL_ERROR "CONTROL_EXECUTABLE must name the built negative control")
endif()

# The compile-time fatal policy must work even when the caller's environment
# asks UBSan to recover. Unrelated launch errors must not satisfy this control.
execute_process(
    COMMAND "${CMAKE_COMMAND}" -E env UBSAN_OPTIONS=halt_on_error=0
            "${CONTROL_EXECUTABLE}"
    RESULT_VARIABLE control_result
    OUTPUT_VARIABLE control_stdout
    ERROR_VARIABLE control_stderr
    TIMEOUT 15)
set(control_output "${control_stdout}\n${control_stderr}")

if("${control_result}" STREQUAL "0")
    message(FATAL_ERROR "UBSan negative control unexpectedly succeeded:\n${control_output}")
endif()
if(NOT control_output MATCHES "runtime error: signed integer overflow")
    message(FATAL_ERROR
        "Negative control failed without the expected UBSan diagnostic (${control_result}):\n${control_output}")
endif()
message(STATUS "UBSan rejected signed overflow (${control_result}) despite halt_on_error=0")
