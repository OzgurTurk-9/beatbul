cmake_minimum_required(VERSION 3.22)
# Uygulamanın sürümü SURUM dosyasında. Buradaki sabit: değişirse JUCE'nin tamamı baştan derlenir.
project(BeatIndirici VERSION 1.0.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

include(FetchContent)
FetchContent_Declare(JUCE GIT_REPOSITORY https://github.com/juce-framework/JUCE.git GIT_TAG 8.0.15 GIT_SHALLOW ON)
FetchContent_MakeAvailable(JUCE)

juce_add_plugin(BeatIndirici
    PRODUCT_NAME "Beat Indirici"
    COMPANY_NAME "Ozgur"
    BUNDLE_ID com.ozgur.beatindirici
    PLUGIN_MANUFACTURER_CODE Ozgr
    PLUGIN_CODE Beat
    FORMATS VST3 Standalone
    IS_SYNTH TRUE
    NEEDS_MIDI_INPUT TRUE
    VST3_CATEGORIES Instrument Tools
    NEEDS_WEB_BROWSER TRUE
    NEEDS_WEBVIEW2 TRUE)

target_sources(BeatIndirici PRIVATE Source/Plugin.cpp)
target_compile_definitions(BeatIndirici PUBLIC
    JUCE_WEB_BROWSER=1
    JUCE_USE_WIN_WEBVIEW2_WITH_STATIC_LINKING=1
    JUCE_USE_CURL=0
    JUCE_VST3_CAN_REPLACE_VST2=0
    JUCE_DISPLAY_SPLASH_SCREEN=0)
target_link_libraries(BeatIndirici
    PRIVATE juce::juce_audio_utils juce::juce_gui_extra
    PUBLIC juce::juce_recommended_config_flags juce::juce_recommended_warning_flags)

if(MSVC)
    target_compile_options(BeatIndirici PUBLIC /MP)
endif()
if(WIN32)
    target_link_libraries(BeatIndirici PRIVATE comctl32)
endif()

if(WIN32)
# Eklentiyi FL Studio gibi yükleyip penceresini açıp kapatan deneme programı.
juce_add_gui_app(PencereDene PRODUCT_NAME "Pencere Dene")
target_sources(PencereDene PRIVATE Deneme/Main.cpp)
target_compile_definitions(PencereDene PRIVATE JUCE_PLUGINHOST_VST3=1 JUCE_WEB_BROWSER=0 JUCE_USE_CURL=0)
target_link_libraries(PencereDene PRIVATE juce::juce_audio_processors juce::juce_recommended_config_flags)
if(MSVC)
    target_compile_options(PencereDene PRIVATE /MP)
endif()
endif()

# Senkron çalmayı sahte bir projeyle deneyen program.
juce_add_console_app(SenkronDene PRODUCT_NAME "Senkron Dene" NEEDS_WEB_BROWSER TRUE NEEDS_WEBVIEW2 TRUE)
target_sources(SenkronDene PRIVATE Deneme/Senkron.cpp)
target_compile_definitions(SenkronDene PRIVATE JUCE_WEB_BROWSER=1 JUCE_USE_WIN_WEBVIEW2_WITH_STATIC_LINKING=1
    JUCE_USE_CURL=0 JUCE_MODAL_LOOPS_PERMITTED=1)
target_link_libraries(SenkronDene PRIVATE juce::juce_audio_utils juce::juce_gui_extra juce::juce_recommended_config_flags)
if(WIN32)
    target_link_libraries(SenkronDene PRIVATE comctl32)
endif()
if(MSVC)
    target_compile_options(SenkronDene PRIVATE /MP)
endif()
