# Beatbul

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark-bg.svg">
  <img src="docs/logo-light-bg.svg" alt="Beatbul logo" height="96">
</picture>

A Windows app for finding beats on YouTube, listening to them, and saving them as WAV or MP3 files that are ready for FL Studio. A VST3 plugin puts the same app inside FL Studio.

Beatbul is a personal project for private use. You are responsible for having the rights to the audio you download.

## Features

- **Search and listen.** Search YouTube by relevance, date or views, and play beats without downloading them.
- **Similar beats.** Give an artist or a link to a song. Beatbul listens to it, describes it ("Drake x Jersey Club type beat", #dark) and lists the beats that sound the most like it.
- **Channels.** Follow beat channels, or sign in with Google to bring in your subscriptions.
- **Sections and loops.** Intros, hooks and other parts are found automatically. Click one to loop it without a gap, in whole bars.
- **Downloads.** WAV (44.1 kHz, 24-bit) or MP3 (320 kbps), with the BPM and key in the file name.
- **FL Studio.** Drag beats from the plugin straight to the Playlist, in the original key or a new one. WAV files carry their tempo, so FL Studio can fit them to the project.

BPM, key, sections, genres and moods are estimates unless the video states them. Check them by ear.

## Installation

1. Close FL Studio.
2. Download `Beatbul-Setup-<version>.exe` from the [latest release](../../releases/latest) and run it. Setup needs an internet connection.
3. The setup is not signed. If Windows warns about it, choose **More info**, then **Run anyway**.

When it starts, Beatbul looks for a newer release on GitHub and installs it before it opens. Windows asks for permission first; if you decline, the current version opens. The update waits while another Beatbul window or a project with the plugin is open. Components such as yt-dlp are kept up to date in the background.

Windows can protect folders such as Music from unknown programs (**Controlled folder access**). Setup adds Beatbul's own copy of Python to the allowed apps, so that beats can be saved there. Uninstalling removes it from the list.

### FL Studio

1. Open **Options > Manage plugins** and select **Find installed plugins**.
2. Add **Beatbul** to a mixer or channel slot.
3. To have WAV files follow the project tempo, turn on **Options > General settings > Advanced > Read sample tempo information**. FL Studio does not read the tempo of MP3 files.

### Upgrading from Beat Indirici

Versions before 1.0.0 were called Beat Indirici. Setup replaces the old app and plugin, and keeps your settings, channels, sign-in and download history. Scan for plugins again in FL Studio afterwards.

### Uninstalling

Remove Beatbul from **Settings > Apps** in Windows. Your beats stay, and so do your settings in `%LOCALAPPDATA%\Beatbul`.

## How it works

The interface is a web page served by a small Python server that only listens on your own computer. The app shows it in a pywebview window. The plugin starts the same server and shows the page with WebView2.

| Path | Contents |
| --- | --- |
| `app/` | Python server, audio analysis and the interface (`app/ui/`) |
| `launcher/` | Installs the Python environment, starts the app, installs updates |
| `plugin/` | VST3 plugin (JUCE) and a program that tests its window |
| `installer/` | Inno Setup script for the setup program |
| `tests/` | Python tests |
| `docs/` | Logo for this page |
| `ci/` | Scripts that test the installed app and plugin on Windows |

Search and downloads use [yt-dlp](https://github.com/yt-dlp/yt-dlp), audio conversion uses [FFmpeg](https://ffmpeg.org), and key detection uses [Keysh](https://pypi.org/project/keysh/), whose model is licensed for non-commercial use only. Genres, moods and likeness come from [Discogs-EffNet](https://essentia.upf.edu/models.html) by the Music Technology Group, Universitat Pompeu Fabra (CC BY-NC-SA 4.0, non-commercial), and [CLAP2-M](https://huggingface.co/laion/clap2-medium-audioxl-s1B) by LAION (Apache 2.0). Both are downloaded on first use, CLAP2-M in a smaller form from the `models` branch, which must not be rewritten. `app/style.npz` adds what was learned on top of them from openly accessible beats on the Internet Archive and songs from MTG-Jamendo.

## Development

To run the app from a clone, open `launcher\start.bat`. It sets up everything it needs in `%LOCALAPPDATA%\Beatbul`.

To run the tests (Python 3.13):

```
pip install -r app/requirements.txt pytest
pytest tests
```

To build the plugin (Visual Studio 2022 and CMake):

```
nuget install Microsoft.Web.WebView2 -OutputDirectory build\webview2
cmake -S plugin -B build -A x64 "-DJUCE_WEBVIEW2_PACKAGE_LOCATION=%CD%\build\webview2"
cmake --build build --config Release --parallel
```

Every push builds the setup on Windows, installs it over an older version, validates the plugin with [pluginval](https://github.com/Tracktion/pluginval) and uninstalls it again.

## Releasing

1. Change `VERSION` and add a section for it to `CHANGELOG.md`.
2. Push to the `hizli-derleme` branch and wait for the build to pass. Always use this branch, because the compiled plugin is cached per branch.
3. Fast-forward `main` to the same commit. The tested setup is released without building it again. Installed copies upgrade to it the next time they start, so keep the name of the setup file as it is.

## Copyright

© 2026 Özgür ([OzgurTurk-9](https://github.com/OzgurTurk-9)). All rights reserved. The code is public to read, but no license is given to copy, change or distribute it. The third-party components it uses keep their own licenses.
