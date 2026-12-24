// Beat İndirici'nin arayüzünü FL Studio içinde gösterir ve inen beat'leri projeye sürükletir.
// Arama, dinleme ve indirme işini uygulamanın kendisi (sunucu.py) yapar.
#include <juce_audio_utils/juce_audio_utils.h>
#include <juce_gui_extra/juce_gui_extra.h>

#if JUCE_WINDOWS
extern "C" __declspec (dllimport) unsigned long __stdcall GetCurrentProcessId();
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
};

class BeatEditor final : public AudioProcessorEditor, private Timer
{
public:
    explicit BeatEditor (BeatProcessor& p) : AudioProcessorEditor (p)
    {
        status.setText (text ("Açılıyor…"), dontSendNotification);
        status.setJustificationType (Justification::centred);
        status.setColour (Label::textColourId, Colours::white);
        addAndMakeVisible (status);
        setResizable (true, true);
        setResizeLimits (720, 480, 2400, 1600);
        setSize (1100, 720);
        backend->restartIfStopped();
        startTimer (100);
    }

    void paint (Graphics& g) override { g.fillAll (background); }

    void resized() override
    {
        status.setBounds (getLocalBounds().reduced (40));
        if (browser != nullptr)
            browser->setBounds (getLocalBounds());
    }

private:
    void timerCallback() override
    {
        if (const auto address = backend->getAddress(); address.isNotEmpty())
        {
            stopTimer();
            open (address);
        }
        else if (const auto problem = backend->getProblem(); problem.isNotEmpty())
        {
            stopTimer();
            status.setText (problem, dontSendNotification);
        }
    }

    void open (const String& address)
    {
        const auto options = WebBrowserComponent::Options{}
            .withBackend (WebBrowserComponent::Options::Backend::webview2)
            .withWinWebView2Options (WebBrowserComponent::Options::WinWebView2{}
                .withUserDataFolder (appFolder().getChildFile ("eklenti-tarayici"))
                .withBackgroundColour (background)
                .withStatusBarDisabled())
            .withKeepPageLoadedWhenBrowserIsHidden()
            .withNativeIntegrationEnabled()
            .withEventListener ("surukle", [this] (const var& event) { drag (event["path"].toString()); });

       #if JUCE_WINDOWS
        if (! WebBrowserComponent::areOptionsSupported (options))
        {
            status.setText (text ("Microsoft Edge WebView2 bulunamadı. Kurup eklentiyi yeniden aç."), dontSendNotification);
            return;
        }
       #endif

        browser = std::make_unique<Browser> (options, address);
        addAndMakeVisible (*browser);
        browser->setBounds (getLocalBounds());
        browser->goToURL (address);
    }

    void drag (const String& path)
    {
        if (! File::isAbsolutePath (path))
            return;
        const File file (path);
        if (file.existsAsFile() && file.hasFileExtension ("wav;mp3"))
            DragAndDropContainer::performExternalDragDropOfFiles ({ file.getFullPathName() }, false, this);
    }

    SharedResourcePointer<Backend> backend;
    Label status;
    std::unique_ptr<Browser> browser;
};

AudioProcessorEditor* BeatProcessor::createEditor() { return new BeatEditor (*this); }
AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new BeatProcessor(); }
