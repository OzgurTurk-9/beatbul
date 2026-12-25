// Beat İndirici'nin arayüzünü FL Studio içinde gösterir ve inen beat'leri projeye sürükletir.
// Arama, dinleme ve indirme işini uygulamanın kendisi (sunucu.py) yapar.
#include <juce_audio_utils/juce_audio_utils.h>
#include <juce_gui_extra/juce_gui_extra.h>
#include "Senkron.h"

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
        {
            const auto lines = StringArray::fromLines (addressFile.loadFileAsString());
            token = lines[1].trim();
            address = lines[0].trim();
        }
        return address;
    }

    String getToken() const { return token; }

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
    String address, token, problem;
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

    void tell (const String& event, const var& data) { browser.emitEventIfBrowserIsVisible (event, data); }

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

class BeatProcessor final : public AudioProcessor, private Timer
{
public:
    BeatProcessor() : AudioProcessor (BusesProperties().withOutput ("Output", AudioChannelSet::stereo(), true))
    {
        WeakReference<BeatProcessor> first (this);  // ilki burada kurulur; sonrakiler başka iş parçacığından alınabilir
    }

    const String getName() const override { return "Beat Indirici"; }
    void prepareToPlay (double, int) override {}
    void releaseResources() override {}
    void processBlock (AudioBuffer<float>& audio, MidiBuffer& midi) override
    {
        midi.clear();
        player.process (audio, getPlayHead(), getSampleRate());
    }
    bool acceptsMidi() const override { return true; }
    bool producesMidi() const override { return false; }
    double getTailLengthSeconds() const override { return 0; }
    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram (int) override {}
    const String getProgramName (int) override { return {}; }
    void changeProgramName (int, const String&) override {}

    // Projeyle birlikte saklanır: proje açılınca beat de yerindedir.
    void getStateInformation (MemoryBlock& out) override
    {
        const ScopedLock hold (savedLock);
        out.replaceAll (saved.toRawUTF8(), saved.getNumBytesAsUTF8());
    }

    void setStateInformation (const void* data, int size) override
    {
        const auto wish = JSON::parse (String::fromUTF8 (static_cast<const char*> (data), size));
        MessageManager::callAsync ([self = WeakReference<BeatProcessor> (this), wish]
        {
            if (self != nullptr)
                self->load (wish);
        });
    }
    bool hasEditor() const override { return true; }
    AudioProcessorEditor* createEditor() override;

    // Sayfadan gelen seçim: { path, title, info, semitones, shift, gain }. path boşsa çalma kapanır.
    void load (const var& wish)
    {
        const auto path = wish["path"].toString();
        const int tone = jlimit (-12, 12, (int) wish["semitones"]);
        player.shift = jlimit (-64.0, 64.0, (double) wish["shift"]);
        player.gain = wish.hasProperty ("gain") ? jlimit (0.0f, 1.0f, (float) wish["gain"]) : 0.8f;
        choice = path.isEmpty() ? var() : wish;
        {
            const ScopedLock hold (savedLock);
            saved = path.isEmpty() ? String() : JSON::toString (wish, true);
        }
        if (path != current.path || tone != current.semitones || state == "failed")
        {
            if (path != current.path)
            {
                player.setClip (nullptr);
                beatBpm = 0;
            }
            current = { path, tone, 0, 0 };
            waited = 0;
            state = path.isEmpty() ? "" : "working";
            error.clear();
        }
        if (path.isNotEmpty())
        {
            startBackend();
            startTimer (100);
        }
        report();
    }

    // Yeni inen beat'i projenin temposuna şimdiden hazırlatır; "Projede çal"a basılınca beklenmez.
    void prepare (const String& path)
    {
        const Wanted soon { path, 0, player.hostBpm, getSampleRate() };
        if (backend == nullptr || path.isEmpty() || soon.bpm <= 0 || soon.rate <= 0)
            return;
        if (const auto address = backend->get().getAddress(); address.isNotEmpty())
            requests.addJob ([soon, address, token = backend->get().getToken()] { post (soon, address, token); });
    }

    void report()
    {
        if (page == nullptr)
            return;
        auto* data = new DynamicObject();
        data->setProperty ("choice", choice);
        data->setProperty ("state", state);
        data->setProperty ("error", error);
        data->setProperty ("beatBpm", beatBpm);
        data->setProperty ("projectBpm", player.hostBpm.load());
        page->tell ("senkronDurum", var (data));
    }

    void startBackend()
    {
        if (backend == nullptr)
            backend = std::make_unique<SharedResourcePointer<Backend>>();
        backend->get().restartIfStopped();
    }

    ~BeatProcessor() override
    {
        stopTimer();
        page.reset();
        requests.removeAllJobs (true, 10000);
    }

    // İlk pencereyle başlar; FL Studio eklentileri tararken sunucu açılmasın.
    std::unique_ptr<SharedResourcePointer<Backend>> backend;
    std::unique_ptr<PageHost> page;  // eklenti penceresi kapansa da kalır

private:
    struct Wanted
    {
        String path;
        int semitones = 0;
        double bpm = 0, rate = 0;
        bool operator== (const Wanted& o) const
        {
            return path == o.path && semitones == o.semitones && std::abs (bpm - o.bpm) < 0.0005 && exactlyEqual (rate, o.rate);
        }
    };

    void timerCallback() override
    {
        if (current.path.isEmpty())
        {
            stopTimer();
            return;
        }
        if (++ticks % 10 == 0)
            report();

        Wanted now { current.path, current.semitones, player.hostBpm, getSampleRate() };
        if (! (now == current))
        {
            // Tempo çevrilirken her ara değer için ses hazırlama; yarım saniye sabit kalsın.
            current = now;
            waited = 0;
            state = "working";
            error.clear();
        }
        ++waited;
        if (state != "working" || waited < 5 || busy || now.bpm <= 0 || now.rate <= 0)
            return;
        const auto address = backend->get().getAddress();
        if (address.isEmpty())
        {
            if (const auto problem = backend->get().getProblem(); problem.isNotEmpty())
                finish (now, {}, problem);
            return;
        }
        busy = true;
        waited = 0;  // hazır değilse yarım saniye sonra yeniden sor
        requests.addJob ([self = WeakReference<BeatProcessor> (this), now, address, token = backend->get().getToken()]
        {
            auto [clip, problem, bpm] = ask (now, address, token);
            MessageManager::callAsync ([self, now, clip = clip, problem = problem, bpm = bpm]
            {
                if (self == nullptr)
                    return;
                self->busy = false;
                if (bpm > 0 && now.path == self->current.path)
                    self->beatBpm = bpm;
                if (clip != nullptr || problem.isNotEmpty())
                    self->finish (now, clip, problem);
                else
                    self->backend->get().restartIfStopped();
            });
        });
    }

    void finish (const Wanted& made, std::shared_ptr<const SyncClip> clip, const String& problem)
    {
        if (! (made == current))
            return;  // bu arada başka bir şey seçildi
        if (clip != nullptr)
            player.setClip (clip);
        state = clip != nullptr ? "ready" : "failed";
        error = problem;
        report();
    }

    // Sunucudan sesi ister; sunucu hazırlamaya başlar ve durumu hemen döner.
    static var post (const Wanted& w, const String& address, const String& token)
    {
        auto* body = new DynamicObject();
        body->setProperty ("path", w.path);
        body->setProperty ("semitones", w.semitones);
        body->setProperty ("bpm", w.bpm);
        body->setProperty ("rate", w.rate);
        const auto stream = URL (address + "api/play").withPOSTData (JSON::toString (var (body), true))
            .createInputStream (URL::InputStreamOptions (URL::ParameterHandling::inPostData)
                .withExtraHeaders ("X-Token: " + token + "\r\nContent-Type: application/json")
                .withConnectionTimeoutMs (4000));
        return stream == nullptr ? var() : JSON::parse (stream->readEntireStreamAsString());
    }

    // Hazırsa sesi okur. Hepsi boşsa daha hazır değil.
    static std::tuple<std::shared_ptr<const SyncClip>, String, double> ask (const Wanted& w, const String& address, const String& token)
    {
        const auto reply = post (w, address, token);
        if (reply["error"].toString().isNotEmpty())
            return { nullptr, reply["error"].toString(), 0 };
        if (reply["state"].toString() != "ready")
            return {};

        WavAudioFormat wav;
        const std::unique_ptr<AudioFormatReader> reader (wav.createReaderFor (File (reply["file"].toString()).createInputStream().release(), true));
        if (reader == nullptr || reader->lengthInSamples > (int64) (w.rate * 1800))
            return { nullptr, text ("Hazırlanan ses açılamadı."), 0 };
        auto clip = std::make_shared<SyncClip>();
        clip->audio.setSize ((int) jmin (2u, reader->numChannels), (int) reader->lengthInSamples);
        reader->read (&clip->audio, 0, (int) reader->lengthInSamples, 0, true, true);
        clip->rate = w.rate;
        clip->bpm = w.bpm;
        clip->start = reply["start"];
        return { clip, {}, (double) reply["bpm"] };
    }

    SyncPlayer player;
    var choice;
    CriticalSection savedLock;
    String saved, state, error;
    Wanted current;
    double beatBpm = 0;
    int waited = 0, ticks = 0;
    bool busy = false;
    ThreadPool requests { 1 };

    JUCE_DECLARE_WEAK_REFERENCEABLE (BeatProcessor)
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
        beat.startBackend();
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
            .withEventListener ("surukle", [] (const var& event) { drag (event["path"].toString(), event["target"].toString()); })
            .withEventListener ("senkron", [&p = beat] (const var& event) { p.load (event); })
            .withEventListener ("hazirla", [&p = beat] (const var& event) { p.prepare (event["path"].toString()); })
            .withEventListener ("senkronSor", [&p = beat] (const var&) { p.report(); });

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
