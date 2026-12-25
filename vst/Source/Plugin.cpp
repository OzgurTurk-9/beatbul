// Beat İndirici'nin arayüzünü FL Studio içinde gösterir ve inen beat'leri projeye sürükletir.
// Arama, dinleme ve indirme işini uygulamanın kendisi (sunucu.py) yapar.
#include <juce_audio_utils/juce_audio_utils.h>
#include <juce_gui_extra/juce_gui_extra.h>

#if JUCE_WINDOWS
 #define NOMINMAX
 #define WIN32_LEAN_AND_MEAN
 #include <windows.h>
 #include <commctrl.h>
#else
 #include <unistd.h>
#endif

using namespace juce;

namespace
{
const Colour background { 0xff0f1012 };

String text (const char* utf8) { return String (CharPointer_UTF8 (utf8)); }

File appFolder()
{
   #if JUCE_WINDOWS
    return File::getSpecialLocation (File::windowsLocalAppData).getChildFile ("BeatIndirici");
   #else
    return File (SystemStats::getEnvironmentVariable ("LOCALAPPDATA", "/tmp")).getChildFile ("BeatIndirici");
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

// FL Studio'da kaç eklenti penceresi açılırsa açılsın tek sunucu çalışır.
class Backend
{
public:
    Backend() { start(); }
    ~Backend() { process.kill(); addressFile.deleteFile(); }

    // Hazırsa adresi döner; değilse boş.
    String getAddress()
    {
        if (address.isEmpty() && addressFile.existsAsFile())
            address = addressFile.loadFileAsString().trim();
        return address;
    }

    String getProblem()
    {
        if (problem.isEmpty() && getAddress().isEmpty() && ! process.isRunning())
            problem = text ("Beat İndirici başlatılamadı. Uygulamayı Baslat.bat ile bir kez açıp tekrar dene.");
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
        const auto script = root.getChildFile ("uygulama/sunucu.py");

        if (! python.existsAsFile() || ! script.existsAsFile())
        {
            problem = text ("Önce Beat İndirici uygulamasını Baslat.bat ile bir kez aç, sonra eklentiyi yeniden aç.");
            return;
        }

        process.start (StringArray { python.getFullPathName(), "-X", "utf8", script.getFullPathName(),
                                     "--adres", addressFile.getFullPathName(),
                                     "--ebeveyn", String (processId()) }, 0);
    }

    File addressFile { File::createTempFile (".adres") };
    ChildProcess process;
    String address, problem;
};

class Browser final : public WebBrowserComponent
{
public:
    Browser (const Options& options, String home) : WebBrowserComponent (options), homeUrl (std::move (home)) {}

    bool pageAboutToLoad (const String& url) override { return url.startsWith (homeUrl) || url == "about:blank"; }
    void newWindowAttemptingToLoad (const String& url) override
    {
        if (url.startsWith ("https://"))
            URL (url).launchInDefaultBrowser();
    }

private:
    String homeUrl;
};

// Sayfayı eklenti penceresinden uzun yaşatır. Pencere kapanınca sayfa gizli bir pencereye taşınır, açılınca geri gelir;
// böylece arama, liste ve oynatıcı yerinde kalır.
class PageHost
{
public:
    // window: eklentinin o anki penceresi. DPI ayarı farklı pencereler birbirine takılamadığı için ona göre kurulur.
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

    ~PageHost()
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
        // Pencere yok edilirken içindekiler de yok olur; sayfayı ondan hemen önce kurtar.
        SetWindowSubclass (owner, watch, (UINT_PTR) this, (DWORD_PTR) this);
       #else
        editor.addAndMakeVisible (frame);
       #endif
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
};
}

class BeatProcessor final : public AudioProcessor
{
public:
    BeatProcessor() : AudioProcessor (BusesProperties().withOutput ("Output", AudioChannelSet::stereo(), true)) {}

    const String getName() const override { return "Beat Indirici"; }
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

    // İlk pencereyle başlar; FL Studio eklentileri tararken sunucu açılmasın.
    std::unique_ptr<SharedResourcePointer<Backend>> backend;
    std::unique_ptr<PageHost> page;  // eklenti penceresi kapansa da kalır
};

class BeatEditor final : public AudioProcessorEditor, private Timer
{
public:
    explicit BeatEditor (BeatProcessor& p) : AudioProcessorEditor (p), beat (p)
    {
        status.setText (text ("Açılıyor…"), dontSendNotification);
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
            timerCallback();  // sayfa hazırsa bekletmeden göster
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
        // Sunucu yeniden başladıysa eski sayfa artık çalışmaz.
        if (beat.page != nullptr && beat.page->url == address && beat.page->attach (*this))
        {
            attached = true;
            return;
        }
        beat.page.reset();

        const auto options = WebBrowserComponent::Options{}
            .withBackend (WebBrowserComponent::Options::Backend::webview2)
            .withWinWebView2Options (WebBrowserComponent::Options::WinWebView2{}
                .withUserDataFolder (appFolder().getChildFile ("eklenti-tarayici"))
                .withBackgroundColour (background)
                .withStatusBarDisabled())
            .withKeepPageLoadedWhenBrowserIsHidden()
            .withNativeIntegrationEnabled()
            .withEventListener ("surukle", [] (const var& event) { drag (event["path"].toString(), event["target"].toString()); });

       #if JUCE_WINDOWS
        if (! WebBrowserComponent::areOptionsSupported (options))
        {
            status.setText (text ("Microsoft Edge WebView2 bulunamadı. Kurup eklentiyi yeniden aç."), dontSendNotification);
            return;
        }
       #endif

        beat.page = std::make_unique<PageHost> (getPeer()->getNativeHandle(), options, address);
        attached = beat.page->attach (*this);
    }

    // target: tonu değişmiş ses önbellekte durur; projede kalıcı olsun diye sürüklenirken beat klasörüne kopyalanır.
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
