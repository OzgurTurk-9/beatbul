// Kullanım: "Senkron Dene" BEAT.wav ÇIKTI.wav
// Sahte bir projede beat'i 120 BPM'de çalar, 8. vuruşta başa sarar, sonra 90 BPM'e geçer; çıkanı dosyaya yazar.
#include "../Source/Plugin.cpp"

struct FakeHead final : public AudioPlayHead
{
    Optional<PositionInfo> getPosition() const override
    {
        PositionInfo p;
        p.setBpm (bpm);
        p.setPpqPosition (beats);
        p.setIsPlaying (playing);
        return p;
    }
    double bpm = 120, beats = 0;
    bool playing = false;
};

int main (int, char** args)
{
    ScopedJuceInitialiser_GUI gui;
    constexpr double rate = 48000;
    constexpr int block = 512;
    BeatProcessor plugin;
    FakeHead head;
    plugin.setPlayHead (&head);
    plugin.setRateAndBufferSizeDetails (rate, block);
    AudioBuffer<float> audio (2, block), heard (2, (int) rate * 60);
    MidiBuffer midi;
    heard.clear();
    int written = 0;

    const auto run = [&] (double seconds, bool keep)
    {
        for (int n = (int) (seconds * rate / block); --n >= 0;)
        {
            plugin.processBlock (audio, midi);
            if (keep)
            {
                for (int c = 0; c < 2; ++c)
                    heard.copyFrom (c, written, audio, c, 0, block);
                written += block;
            }
            if (head.playing)
                head.beats += block / rate * head.bpm / 60;
        }
    };
    // Ses hazır olana kadar bekle: çalarken ses gelmeye başlar.
    const auto waitForSound = [&]
    {
        for (int i = 0; i < 600; ++i)
        {
            head.playing = true;
            head.beats = 4;
            run (0.05, false);
            head.playing = false;
            const bool ready = audio.getMagnitude (0, block) > 1.0e-4f;
            run (0.05, false);
            if (ready)
                return true;
            MessageManager::getInstance()->runDispatchLoopUntil (100);
        }
        return false;
    };

    // Kaydedilmiş proje durumundan açılıyor
    auto* wish = new DynamicObject();
    wish->setProperty ("path", String (CharPointer_UTF8 (args[1])));
    wish->setProperty ("semitones", 0);
    wish->setProperty ("gain", 1.0);
    const auto text = JSON::toString (var (wish), true);
    plugin.setStateInformation (text.toRawUTF8(), (int) text.getNumBytesAsUTF8());
    run (0.1, false);
    MessageManager::getInstance()->runDispatchLoopUntil (100);

    if (! waitForSound())
    {
        std::cout << "ses gelmedi" << std::endl;
        return 1;
    }
    head.beats = 0;
    head.playing = true;
    run (4, true);
    head.beats = 0;
    run (4, true);
    head.playing = false;
    run (1, true);
    std::cout << "120: " << written << std::endl;

    head.bpm = 90;
    run (0.1, false);
    if (! waitForSound())
        return 1;
    head.beats = 0;
    head.playing = true;
    run (8, true);

    MemoryBlock state;
    plugin.getStateInformation (state);
    std::cout << "durum: " << state.toString() << std::endl;
    const File out { String (CharPointer_UTF8 (args[2])) };
    out.deleteFile();
    WavAudioFormat wav;
    std::unique_ptr<AudioFormatWriter> writer (wav.createWriterFor (out.createOutputStream().release(), rate, 2, 24, {}, 0));
    writer->writeFromAudioSampleBuffer (heard, 0, written);
    return 0;
}
