# JUCE keeps its WebView2 object private, but the plugin needs it to put a hidden page to sleep.
# This adds a function pointer that JUCE calls with each new WebView2.
set(file "${juce_SOURCE_DIR}/modules/juce_gui_extra/native/juce_WebBrowserComponent_windows.cpp")
file(READ "${file}" text)
string(REPLACE "\r\n" "\n" text "${text}")
if(NOT text MATCHES "webView2Created")
    foreach(change
            "class WebBrowserComponent::Impl::Platform::WebView2 final|void (*webView2Created) (WebBrowserComponent&, void*) = nullptr@\n\nclass WebBrowserComponent::Impl::Platform::WebView2 final"
            "    void setWebViewPreferences()\n    {\n|    void setWebViewPreferences()\n    {\n        if (webView2Created != nullptr)\n            webView2Created (owner, static_cast<ICoreWebView2*> (webView))@\n\n")
        string(REPLACE "|" ";" change "${change}")
        list(GET change 0 old)
        list(GET change 1 new)
        string(REPLACE "@" ";" new "${new}")
        string(FIND "${text}" "${old}" found)
        if(found EQUAL -1)
            message(FATAL_ERROR "JUCE has changed: update patch-juce.cmake")
        endif()
        string(REPLACE "${old}" "${new}" text "${text}")
    endforeach()
    file(WRITE "${file}" "${text}")
endif()
