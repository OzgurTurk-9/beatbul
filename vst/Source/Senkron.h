// İndirilmiş beat'i FL Studio projesiyle birlikte çalar. Ses, projenin temposunda ve seçilen tonda önceden hazırlanıp
// belleğe alınır; çalarken yalnızca projenin konumundan okunur. Böylece sarma ve döngüde de yerinde kalır.
#pragma once
#include <juce_audio_utils/juce_audio_utils.h>

struct SyncClip
{
    juce::AudioBuffer<float> audio;
    double rate = 0, bpm = 0, start = 0;  // start: ilk ölçü başı, saniye
};

class SyncPlayer
{
public:
    // Mesaj iş parçacığından
    void setClip (std::shared_ptr<const SyncClip> next)
    {
        const juce::SpinLock::ScopedLockType hold (lock);
        std::swap (clip, next);
        level = 0;
    }

    std::atomic<double> shift { 0 };  // vuruş
    std::atomic<float> gain { 0.8f };
    std::atomic<double> hostBpm { 0 };
    std::atomic<bool> hostPlaying { false };

    // Ses iş parçacığından
    void process (juce::AudioBuffer<float>& out, juce::AudioPlayHead* head, double rate)
    {
        out.clear();
        double bpm = 0, beats = 0;
        bool playing = false;
        if (head != nullptr)
            if (const auto now = head->getPosition())
            {
                bpm = now->getBpm().orFallback (0);
                playing = now->getIsPlaying() && bpm > 0;
                beats = now->getPpqPosition().orFallback (now->getTimeInSeconds().orFallback (0) * bpm / 60);
            }
        if (bpm > 0)
            hostBpm = bpm;
        hostPlaying = playing;

        const juce::SpinLock::ScopedTryLockType hold (lock);
        if (! hold.isLocked() || clip == nullptr)
            return;

        // Tempo değiştiyse yeni ses hazır olana kadar sus: kayık çalmaktan iyidir.
        const bool active = playing && std::abs (clip->bpm - bpm) < 0.005 && juce::exactlyEqual (clip->rate, rate);
        if (active)
        {
            const auto wanted = (juce::int64) std::llround (((beats - shift) * 60 / bpm + clip->start) * rate);
            if (level <= 0 || std::abs (wanted - at) > (juce::int64) (0.005 * rate))
            {
                at = wanted;
                level = 0;
            }
        }
        else if (level <= 0)
            return;

        const float step = (float) ((active ? 1 : -1) / (0.004 * rate));
        const float loud = gain;
        const int length = clip->audio.getNumSamples();
        for (int i = 0; i < out.getNumSamples(); ++i, ++at)
        {
            level = juce::jlimit (0.0f, 1.0f, level + step);
            if (at >= 0 && at < length)
                for (int c = 0; c < out.getNumChannels(); ++c)
                    out.setSample (c, i, clip->audio.getSample (juce::jmin (c, clip->audio.getNumChannels() - 1), (int) at) * level * loud);
        }
    }

private:
    juce::SpinLock lock;
    std::shared_ptr<const SyncClip> clip;
    juce::int64 at = 0;
    float level = 0;
};
