cmake_minimum_required(VERSION 3.22)
# The product version is in the VERSION file. This one stays fixed: changing it recompiles all of JUCE.
project(Beatbul VERSION 1.0.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

include(FetchContent)
FetchContent_Declare(JUCE GIT_REPOSITORY https://github.com/juce-framework/JUCE.git GIT_TAG 8.0.15 GIT_SHALLOW ON)
FetchContent_MakeAvailable(JUCE)
if(WIN32)
    include(patch-juce.cmake)
endif()

juce_add_plugin(Beatbul
    PRODUCT_NAME "Beatbul"
    COMPANY_NAME "Ozgur"
    BUNDLE_ID com.ozgur.beatbul
    # These two codes identify the plugin in saved projects. Never change them.
    PLUGIN_MANUFACTURER_CODE Ozgr
    PLUGIN_CODE Beat
    FORMATS VST3 Standalone
    IS_SYNTH TRUE
    NEEDS_MIDI_INPUT TRUE
    VST3_CATEGORIES Instrument Tools
    NEEDS_WEB_BROWSER TRUE
    NEEDS_WEBVIEW2 TRUE)

target_sources(Beatbul PRIVATE Source/Plugin.cpp)
target_compile_definitions(Beatbul PUBLIC
    JUCE_WEB_BROWSER=1
    JUCE_USE_WIN_WEBVIEW2_WITH_STATIC_LINKING=1
    JUCE_USE_CURL=0
    JUCE_VST3_CAN_REPLACE_VST2=0
    JUCE_DISPLAY_SPLASH_SCREEN=0)
target_link_libraries(Beatbul
    PRIVATE juce::juce_audio_utils juce::juce_gui_extra
    PUBLIC juce::juce_recommended_config_flags juce::juce_recommended_warning_flags)

if(MSVC)
    target_compile_options(Beatbul PUBLIC /MP)
endif()
if(WIN32)
    target_link_libraries(Beatbul PRIVATE comctl32)
endif()

if(WIN32)
# Test program that loads the plugin like FL Studio does and opens and closes its window.
juce_add_gui_app(WindowTest PRODUCT_NAME "Window Test")
target_sources(WindowTest PRIVATE WindowTest/Main.cpp)
target_compile_definitions(WindowTest PRIVATE JUCE_PLUGINHOST_VST3=1 JUCE_WEB_BROWSER=0 JUCE_USE_CURL=0)
target_link_libraries(WindowTest PRIVATE juce::juce_audio_processors juce::juce_recommended_config_flags)
if(MSVC)
    target_compile_options(WindowTest PRIVATE /MP)
endif()
endif()
