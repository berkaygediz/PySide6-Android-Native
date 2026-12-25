cmake_minimum_required(VERSION 3.22.1)
project(pyside6_android_entry LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(NOT DEFINED APP_LIB_NAME)
    set(APP_LIB_NAME "pysideapp")
endif()
if(NOT DEFINED ANDROID_ABI)
    set(ANDROID_ABI "arm64-v8a")
endif()
if(NOT DEFINED PYTHON_INCLUDE_DIR)
    message(FATAL_ERROR "PYTHON_INCLUDE_DIR must be provided")
endif()
if(NOT DEFINED PYTHON_LIBRARY)
    message(FATAL_ERROR "PYTHON_LIBRARY must be provided")
endif()

set(TARGET_NAME "${APP_LIB_NAME}_${ANDROID_ABI}")

add_library(${TARGET_NAME} SHARED
    py_android_main.cpp
)

set_target_properties(${TARGET_NAME} PROPERTIES
    PREFIX "lib"
    OUTPUT_NAME "${TARGET_NAME}"
    SUFFIX ".so"
)

target_compile_definitions(${TARGET_NAME} PRIVATE
    PYSIDE_APP_TAG="${APP_LIB_NAME}Native"
    PYSIDE_ARGV0=L"${APP_LIB_NAME}"
)

target_include_directories(${TARGET_NAME} PRIVATE
    "${PYTHON_INCLUDE_DIR}"
)

target_link_options(${TARGET_NAME} PRIVATE
    -Wl,-z,max-page-size=16384
)

find_library(ANDROID_LOG_LIB log)
find_library(ANDROID_NATIVE_LIB android)

target_link_libraries(${TARGET_NAME} PRIVATE
    "${PYTHON_LIBRARY}"
    "${ANDROID_LOG_LIB}"
    "${ANDROID_NATIVE_LIB}"
)
