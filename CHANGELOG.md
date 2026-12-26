# Changelog

## 1.5.2

- The interface adapts to the size of its window, in FL Studio and in the app. In a smaller window the video sits in the player bar instead of covering the beats and the downloads, the sections get the full width, and three beats fit next to each other.
- The volume no longer overlaps the sections, and is there in small windows too.
- The plugin window can no longer be made so small that the interface does not fit.

## 1.5.1

- Setup allows Beatbul to save beats when Windows' "Controlled folder access" protects the Music folder, so the first download is no longer blocked. Uninstalling takes the permission back.

## 1.5.0

- Beatbul updates itself. When it starts, it looks for a new version on GitHub, installs it and opens. Windows asks for permission first; if you choose No, the current version opens.
- The update waits while another Beatbul window or a project with the plugin is open, so it never closes FL Studio.

## 1.4.0

- "My channels" now has all beats of the channels you follow, not only their last 15 videos. The first time, they are read in the background, which can take several minutes with many channels. After that the list opens right away.
- New orders "Trending" (the most views a day in the last month) and "Random", in "My channels" and in searches.
- "Refresh" shows other beats each time, picked at random from old and new ones of all channels.
- "Newest" looks for new videos by itself when you come back to it, and no longer mixes up the order of videos for which YouTube only says "2 days ago".
- "Beats only" leaves out tutorials, vlogs, reactions, beatboxing, sample packs and finished songs, and videos with "beat" in another sense.
- Channels that have nothing to do with music are left out and no longer looked through. "Manage channels" lists them and can bring one back.
- If you signed in with Google, your YouTube subscriptions are updated automatically every few hours. A channel you removed in Beatbul stays removed.

## 1.3.0

- Right-click a text field to cut, copy, paste or select all.
- Right-click a beat in a list, in the player or under Downloads to play it, copy its YouTube link or title, open it on YouTube, find similar beats or download it.
- Right-click selected text to copy it.

## 1.2.0

- New "Similar" tab: type an artist, or paste a YouTube or Spotify link to a song, and get beats that suit it.
- Beatbul listens to the song and describes it, such as "Drake x Jersey Club type beat", with tags such as #dark, #emotional, #hard or #chill, and its BPM and key.
- The first 16 beats found are listened to as well. The ones that sound the most like the song come first, with their own tags.
- What a producer writes in the title or description counts as well, such as "Dark Drill Type Beat".
- Click a tag to correct it. Beatbul remembers it, and uses it for tracks that sound very much alike.

## 1.1.1

- Beatbul has a logo. It is the icon of the app, its window and its shortcuts, and is shown at the top of the app and the plugin.

## 1.1.0

- FL Studio goes first when the CPU is busy: the plugin's background work gives way to your project.
- A beat keeps playing when you close the plugin window. When nothing plays, the closed window goes to sleep and uses less memory.
- Changing the key of a beat is faster.
- Finding the key of a beat no longer leaves about 200 MB in use afterwards.

## 1.0.0

- Beat Indirici is now called Beatbul.
- The app, the FL Studio plugin and the setup are in English.
- Your settings, channels, sign-in and download history move over automatically, and the old app and plugin are removed.
- FL Studio: scan for plugins once more after the update (Options > Manage plugins > Find installed plugins).

## 0.9.2

- FL Studio plugin: removed "Play in project".
- FL Studio plugin: added a "Change key" button to the downloads list, for dragging a beat in another key.

## 0.9.1

- The app opens without waiting for the update check. Updates download in the background and apply at the next start.
- Each beat is downloaded once. Loops, WAV and MP3 share the same audio.
- Searches from the last 10 minutes load instantly.
- FL Studio plugin: downloaded beats are prepared for the project tempo right away.

## 0.9.0

- FL Studio plugin: play a downloaded beat through the mixer, in time with the project.
- FL Studio plugin: change the key of a beat in semitones and drag the result to the Playlist.
- Section loops play without a gap and are exactly 4, 8 or 16 bars long.

## 0.8.0

- Sort search results by relevance, date or views, and filter them by upload date.
- Sort channels by newest or most viewed.

## 0.7.0

- Sections such as the intro, hook and outro are found while a beat plays. Click one to loop it.
- FL Studio plugin: closing and reopening the window no longer reloads the page.
- The downloads list includes earlier downloads and beats already in the folder.

## 0.6.0

- Beats play in YouTube's own embedded player.
- Sign in with Google in the app to see the channels you subscribe to.

## 0.5.1

- Fixed Python failing to start after installation on some computers (error 448).

## 0.5.0

- First release: one setup for the Windows app and the FL Studio plugin.
