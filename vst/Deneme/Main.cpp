// Kullanım: "Pencere Dene.exe" EKLENTİ.vst3 GÜNLÜK. Pencereyi üç kez açıp kapatır, anları günlüğe yazar.
#include <juce_audio_processors/juce_audio_processors.h>

using namespace juce;

class DenemeApp final : public JUCEApplication, private Timer
{
public:
    const String getApplicationName() override { return "Pencere Dene"; }
    const String getApplicationVersion() override { return "1"; }
    void shutdown() override { stopTimer(); window.reset(); plugin.reset(); note ("bitti"); }

    void initialise (const String&) override
    {
        const auto args = getCommandLineParameterArray();
        log = File (args[1]);
        VST3PluginFormat format;
        OwnedArray<PluginDescription> found;
        format.findAllTypesForFile (found, args[0]);
        String error;
        if (! found.isEmpty())
            plugin = format.createInstanceFromDescription (*found[0], 44100, 512, error);
        if (plugin == nullptr)
        {
            note ("yuklenemedi " + error);
            quit();
            return;
        }
        timerCallback();
    }

private:
    void timerCallback() override
    {
        if (window == nullptr && opened == 3)
            return quit();
        if (window == nullptr)
        {
            window = std::make_unique<DocumentWindow> ("deneme", Colours::red, 0);
            window->setUsingNativeTitleBar (true);
            window->setContentOwned (plugin->createEditorIfNeeded(), true);
            window->setTopLeftPosition (20 + 40 * opened, 40);
            window->setAlwaysOnTop (true);
            window->setVisible (true);
            note ("acildi");
            startTimer (opened++ == 0 ? 25000 : 6000);
        }
        else
        {
            snapshot();
            window.reset();
            note ("kapandi");
            startTimer (4000);
        }
    }

    // Sayfa gerçekten görünüyor mu: ekranda pencerenin olduğu yerin renkleri.
    void snapshot()
    {
        const auto image = Desktop::getInstance().getDisplays().getPrimaryDisplay() != nullptr
                         ? createSnapshotOfNativeWindow (window->getPeer()->getNativeHandle()) : Image();
        std::map<uint32, int> colours;
        for (int y = 0; y < image.getHeight(); y += 3)
            for (int x = 0; x < image.getWidth(); x += 3)
                ++colours[image.getPixelAt (x, y).getARGB() & 0xffffff];
        note ("goruntu " + String (image.getWidth()) + "x" + String (image.getHeight()) + " renk " + String ((int) colours.size()));
    }

    void note (const String& text) { log.appendText (String (Time::currentTimeMillis()) + " " + text + "\n"); }

    File log;
    std::unique_ptr<AudioPluginInstance> plugin;
    std::unique_ptr<DocumentWindow> window;
    int opened = 0;
};

START_JUCE_APPLICATION (DenemeApp)
