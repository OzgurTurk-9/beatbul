// Usage: "Window Test.exe" PLUGIN.vst3 LOG. Opens and closes the window three times and logs when.
// The first time it stays closed long enough for the page to fall asleep.
#include <juce_audio_processors/juce_audio_processors.h>
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

using namespace juce;

class WindowTestApp final : public JUCEApplication, private Timer
{
public:
    const String getApplicationName() override { return "Window Test"; }
    const String getApplicationVersion() override { return "1"; }
    void shutdown() override { stopTimer(); window.reset(); plugin.reset(); note ("finished"); }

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
            note ("load failed " + error);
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
            window = std::make_unique<DocumentWindow> ("test", Colours::red, 0);
            window->setUsingNativeTitleBar (true);
            window->setContentOwned (plugin->createEditorIfNeeded(), true);
            window->setTopLeftPosition (20 + 40 * opened, 40);
            window->setAlwaysOnTop (true);
            window->setVisible (true);
            note ("opened");
            startTimer (opened++ == 0 ? 25000 : 6000);
        }
        else
        {
            snapshot();
            window.reset();
            note ("closed");
            startTimer (opened == 1 ? 50000 : 4000);
        }
    }

    // Is the page really visible: the colours on screen where the window is.
    void snapshot()
    {
        RECT r;
        GetWindowRect ((HWND) window->getPeer()->getNativeHandle(), &r);
        const int width = r.right - r.left, height = r.bottom - r.top;
        auto screen = GetDC (nullptr);
        auto copy = CreateCompatibleDC (screen);
        auto bitmap = CreateCompatibleBitmap (screen, width, height);
        SelectObject (copy, bitmap);
        BitBlt (copy, 0, 0, width, height, screen, r.left, r.top, SRCCOPY);
        std::map<COLORREF, int> colours;
        for (int y = 60; y < height - 20; y += 2)
            for (int x = 20; x < width - 20; x += 2)
                ++colours[GetPixel (copy, x, y)];
        DeleteDC (copy);
        DeleteObject (bitmap);
        ReleaseDC (nullptr, screen);
        note ("snapshot " + String (width) + "x" + String (height) + " colours " + String ((int) colours.size()));
    }

    void note (const String& text) { log.appendText (String (Time::currentTimeMillis()) + " " + text + "\n"); }

    File log;
    std::unique_ptr<AudioPluginInstance> plugin;
    std::unique_ptr<DocumentWindow> window;
    int opened = 0;
};

START_JUCE_APPLICATION (WindowTestApp)
