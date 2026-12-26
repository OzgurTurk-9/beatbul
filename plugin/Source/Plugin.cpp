// Shows the Beatbul interface inside FL Studio and lets downloaded beats be dragged into the project.
// Searching, listening and downloading are done by the app itself (app/headless.py).
#include <juce_audio_utils/juce_audio_utils.h>
#include <juce_gui_extra/juce_gui_extra.h>

#if JUCE_WINDOWS
 #define NOMINMAX
 #define WIN32_LEAN_AND_MEAN
 #include <windows.h>
 #include <commctrl.h>
 #include <wrl.h>
 #include <WebView2.h>
#else
 #include <unistd.h>
#endif

using namespace juce;

#if JUCE_WINDOWS
// Added to JUCE by plugin/patch-juce.cmake: called with every new ICoreWebView2, which JUCE itself keeps private.
namespace juce { extern void (*webView2Created) (WebBrowserComponent&, void*); }
#endif

namespace
{
const Colour background { 0xff0f1012 };

String text (const char* utf8) { return String (CharPointer_UTF8 (utf8)); }

File appFolder()
{
   #if JUCE_WINDOWS
    return File::getSpecialLocation (File::windowsLocalAppData).getChildFile ("Beatbul");
   #else
    return File (SystemStats::getEnvironmentVariable ("LOCALAPPDATA", "/tmp")).getChildFile ("Beatbul");
   #endif
}

int processId()
{
   #if JUCE_WINDOWS
    return (int) GetCurrentProcessId();
   #else
    return (int) getpid();
   #endif
}

// One server runs no matter how many plugin instances are open.
class Backend
{
public:
    Backend() { start(); }
    ~Backend() { process.kill(); addressFile.deleteFile(); }

    // Returns the address once it is ready, otherwise an empty string.
    String getAddress()
    {
        if (address.isEmpty() && addressFile.existsAsFile())
            address = addressFile.loadFileAsString().trim();
        return address;
    }

    String getProblem()
    {
        if (problem.isEmpty() && getAddress().isEmpty() && ! process.isRunning())
            problem = text ("Beatbul could not start. Open the Beatbul app once from the Start menu, then try again.");
        return problem;
    }

    void restartIfStopped()
    {
        if (process.isRunning())
            return;
        address.clear();
        problem.clear();
        addressFile.deleteFile();
        start();
    }

private:
    void start()
    {
        const auto root = appFolder();
       #if JUCE_WINDOWS
        const auto python = root.getChildFile ("venv/Scripts/pythonw.exe");
       #else
        const auto python = root.getChildFile ("venv/bin/python");
       #endif
        const auto script = root.getChildFile ("app/headless.py");

        if (! python.existsAsFile() || ! script.existsAsFile())
        {
            problem = text ("Open the Beatbul app once from the Start menu, then reopen the plugin.");
            return;
        }

        process.start (StringArray { python.getFullPathName(), "-X", "utf8", script.getFullPathName(),
                                     "--address-file", addressFile.getFullPathName(),
                                     "--parent-pid", String (processId()) }, 0);
    }

    File addressFile { File::createTempFile (".address") };
    ChildProcess process;
    String address, problem;
};

class Browser final : public WebBrowserComponent
{
public:
    Browser (const Options& options, String home) : WebBrowserComponent (options), homeUrl (std::move (home))
    {
       #if JUCE_WINDOWS
        webView2Created = [] (WebBrowserComponent& component, void* view)
        {
            if (auto* browser = dynamic_cast<Browser*> (&component))
                browser->webView = static_cast<ICoreWebView2*> (view);
        };
       #endif
    }

    bool isPlaying() const
    {
        BOOL playing = FALSE;
       #if JUCE_WINDOWS
        Microsoft::WRL::ComPtr<ICoreWebView2_8> view;
        if (webView != nullptr && SUCCEEDED (webView.As (&view)))
            view->get_IsDocumentPlayingAudio (&playing);
       #endif
        return playing;
    }

    // Stops the page's scripts and lets Windows take back memory. Only works while the page is hidden; showing it wakes it up.
    // Returns true once there is nothing left to do.
    bool sleep()
    {
       #if JUCE_WINDOWS
        Microsoft::WRL::ComPtr<ICoreWebView2_3> view;
        if (webView == nullptr || FAILED (webView.As (&view)))
            return true;
        BOOL asleep = FALSE;
        view->get_IsSuspended (&asleep);
        if (asleep)
            return true;
        view->TrySuspend (Microsoft::WRL::Callback<ICoreWebView2TrySuspendCompletedHandler> (
            [] (HRESULT, BOOL) { return S_OK; }).Get());
        return false;
       #else
        return true;
       #endif
    }

    bool pageAboutToLoad (const String& url) override { return url.startsWith (homeUrl) || url == "about:blank"; }
    void newWindowAttemptingToLoad (const String& url) override
    {
        if (url.startsWith ("https://"))
            URL (url).launchInDefaultBrowser();
    }

private:
    String homeUrl;
   #if JUCE_WINDOWS
    Microsoft::WRL::ComPtr<ICoreWebView2> webView;
   #endif
};

// Keeps the page alive longer than the plugin window. When the window closes, the page moves to a hidden window and
// comes back when it opens again, so the search, the list and the player stay as they were. A beat keeps playing
// meanwhile; when nothing plays, the page is put to sleep.
class PageHost final : private Timer
{
public:
    // window: the plugin's current window. Windows with different DPI settings cannot be nested, so this one decides.
    PageHost (void* window, const WebBrowserComponent::Options& options, const String& address)
        : url (address), browser (options, address)
    {
       #if JUCE_WINDOWS
        const auto before = SetThreadDpiAwarenessContext (GetWindowDpiAwarenessContext ((HWND) window));
        parking = CreateWindowExW (WS_EX_TOOLWINDOW, L"STATIC", L"", WS_POPUP, 0, 0, 100, 100, nullptr, nullptr, nullptr, nullptr);
        frame.addToDesktop (0, parking);
        SetThreadDpiAwarenessContext (before);
       #else
        ignoreUnused (window);
       #endif
        frame.browser = &browser;
        frame.addAndMakeVisible (browser);
    }

    ~PageHost() override
    {
        detach();
       #if JUCE_WINDOWS
        frame.removeFromDesktop();
        DestroyWindow (parking);
       #endif
    }

    bool attach (Component& editor)
    {
        detach();
       #if JUCE_WINDOWS
        auto* window = (HWND) editor.getPeer()->getNativeHandle();
        if (SetParent (handle(), window) == nullptr)
            return false;
        owner = window;
        // Destroying a window destroys its children, so rescue the page just before that.
        SetWindowSubclass (owner, watch, (UINT_PTR) this, (DWORD_PTR) this);
       #else
        editor.addAndMakeVisible (frame);
       #endif
        stopTimer();
        fit (editor);
        frame.setVisible (true);
        if (! loaded)
        {
            loaded = true;
            browser.goToURL (url);
        }
        return true;
    }

    void detach()
    {
       #if JUCE_WINDOWS
        if (owner == nullptr)
            return;
        RemoveWindowSubclass (owner, watch, (UINT_PTR) this);
        owner = nullptr;
        frame.setVisible (false);
        SetParent (handle(), parking);
       #else
        if (auto* parent = frame.getParentComponent())
            parent->removeChildComponent (&frame);
       #endif
        silentChecks = 0;
        startTimer (10000);
    }

    void fit (Component& editor)
    {
       #if JUCE_WINDOWS
        auto* peer = editor.getPeer();
        if (owner == nullptr || peer == nullptr)
            return;
        const auto area = (peer->getAreaCoveredBy (editor).toDouble() * peer->getPlatformScaleFactor()).toNearestInt();
        SetWindowPos (handle(), HWND_TOP, area.getX(), area.getY(), area.getWidth(), area.getHeight(), SWP_NOACTIVATE);
       #else
        frame.setBounds (editor.getLocalBounds());
       #endif
    }

    const String url;

private:
    struct Frame final : public Component
    {
        Frame() { setOpaque (true); }
        void paint (Graphics& g) override { g.fillAll (background); }
        void resized() override
        {
            if (browser != nullptr)
                browser->setBounds (getLocalBounds());
        }
        Component* browser = nullptr;
    };

    void timerCallback() override
    {
        // It is also silent for a few seconds between two beats, so do not sleep at the first sign of silence.
        silentChecks = browser.isPlaying() ? 0 : silentChecks + 1;
        if (silentChecks >= 2 && browser.sleep())
            stopTimer();
    }

   #if JUCE_WINDOWS
    HWND handle() const { return (HWND) frame.getPeer()->getNativeHandle(); }

    static LRESULT CALLBACK watch (HWND window, UINT message, WPARAM w, LPARAM l, UINT_PTR, DWORD_PTR self)
    {
        if (message == WM_DESTROY)
            reinterpret_cast<PageHost*> (self)->detach();
        return DefSubclassProc (window, message, w, l);
    }

    HWND parking = nullptr, owner = nullptr;
   #endif

    Frame frame;
    Browser browser;
    bool loaded = false;
    int silentChecks = 0;
};
}

class BeatProcessor final : public AudioProcessor
{
public:
    BeatProcessor() : AudioProcessor (BusesProperties().withOutput ("Output", AudioChannelSet::stereo(), true)) {}

    const String getName() const override { return "Beatbul"; }
    void prepareToPlay (double, int) override {}
    void releaseResources() override {}
    void processBlock (AudioBuffer<float>& audio, MidiBuffer& midi) override { audio.clear(); midi.clear(); }
    bool acceptsMidi() const override { return true; }
    bool producesMidi() const override { return false; }
    double getTailLengthSeconds() const override { return 0; }
    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram (int) override {}
    const String getProgramName (int) override { return {}; }
    void changeProgramName (int, const String&) override {}
    void getStateInformation (MemoryBlock&) override {}
    void setStateInformation (const void*, int) override {}
    bool hasEditor() const override { return true; }
    AudioProcessorEditor* createEditor() override;

    // Starts with the first window, so that no server runs while FL Studio scans plugins.
    std::unique_ptr<SharedResourcePointer<Backend>> backend;
    std::unique_ptr<PageHost> page;  // outlives the plugin window
};

class BeatEditor final : public AudioProcessorEditor, private Timer
{
public:
    explicit BeatEditor (BeatProcessor& p) : AudioProcessorEditor (p), beat (p)
    {
        status.setText (text ("Opening…"), dontSendNotification);
        status.setJustificationType (Justification::centred);
        status.setColour (Label::textColourId, Colours::white);
        addAndMakeVisible (status);
        setResizable (true, true);
        setResizeLimits (720, 480, 2400, 1600);
        setSize (1100, 720);
        if (beat.backend == nullptr)
            beat.backend = std::make_unique<SharedResourcePointer<Backend>>();
        backend().restartIfStopped();
        startTimer (50);
    }

    ~BeatEditor() override
    {
        if (beat.page != nullptr)
            beat.page->detach();
    }

    void paint (Graphics& g) override { g.fillAll (background); }

    void resized() override
    {
        status.setBounds (getLocalBounds().reduced (40));
        if (attached)
            beat.page->fit (*this);
    }

    void parentHierarchyChanged() override
    {
        if (beat.page != nullptr)
            timerCallback();  // show the page right away if it is ready
    }

private:
    Backend& backend() { return beat.backend->get(); }

    void timerCallback() override
    {
        if (attached || getPeer() == nullptr)
            return;
        if (const auto address = backend().getAddress(); address.isNotEmpty())
        {
            stopTimer();
            show (address);
        }
        else if (const auto problem = backend().getProblem(); problem.isNotEmpty())
        {
            stopTimer();
            status.setText (problem, dontSendNotification);
        }
    }

    void show (const String& address)
    {
        // If the server was restarted, the old page no longer works.
        if (beat.page != nullptr && beat.page->url == address && beat.page->attach (*this))
        {
            attached = true;
            return;
        }
        beat.page.reset();

        const auto options = WebBrowserComponent::Options{}
            .withBackend (WebBrowserComponent::Options::Backend::webview2)
            .withWinWebView2Options (WebBrowserComponent::Options::WinWebView2{}
                .withUserDataFolder (appFolder().getChildFile ("plugin-browser"))
                .withBackgroundColour (background)
                .withStatusBarDisabled())
            .withKeepPageLoadedWhenBrowserIsHidden()
            .withNativeIntegrationEnabled()
            .withEventListener ("drag", [] (const var& event) { drag (event["path"].toString(), event["target"].toString()); });

       #if JUCE_WINDOWS
        if (! WebBrowserComponent::areOptionsSupported (options))
        {
            status.setText (text ("Microsoft Edge WebView2 was not found. Install it, then reopen the plugin."), dontSendNotification);
            return;
        }
       #endif

        beat.page = std::make_unique<PageHost> (getPeer()->getNativeHandle(), options, address);
        attached = beat.page->attach (*this);
    }

    // target: transposed audio lives in the cache. It is copied to the beat folder when dragged, so the project can rely on it.
    static void drag (const String& path, const String& target)
    {
        if (! File::isAbsolutePath (path))
            return;
        File file (path);
        if (File::isAbsolutePath (target) && target.endsWithIgnoreCase (".wav") && file.existsAsFile())
        {
            const File copy (target);
            if (copy.getSize() != file.getSize()
                && (copy.getParentDirectory().createDirectory().failed() || ! file.copyFileTo (copy)))
                return;
            file = copy;
        }
        if (file.existsAsFile() && file.hasFileExtension ("wav;mp3"))
            DragAndDropContainer::performExternalDragDropOfFiles ({ file.getFullPathName() }, false);
    }

    BeatProcessor& beat;
    Label status;
    bool attached = false;
};

AudioProcessorEditor* BeatProcessor::createEditor() { return new BeatEditor (*this); }
AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new BeatProcessor(); }
