BlackBone Live
==============

Install:  run setup.bat once.   Update an existing install: run update.bat.
Start:    use the "BlackBone Live" shortcut on your Desktop (created by setup/update).

Discord
-------
Nothing to set up: open the Discord desktop app (not the browser version) and turn it on in the Discord tab.

Studio tab
----------
- Voice effects: equalizer, compressor, filters (telephone, radio, megaphone), distortion, robot, chorus, echo and reverb, with one-click looks.
  They are applied to your converted voice only, never to the song under it, and they are included in recordings.
- Soundboard: drop audio files, play them with a click or a hotkey. Press Start on Live first.
- Hotkeys work everywhere (default Ctrl+Alt+F1 ... F8). Click a key box and press your own combination.
- Music tab: "Record every song automatically" saves one file per song in the Library, with its cover.
- Library: press MP3 on a recording to make an MP3 copy.
- Audio tab: "Set up for calls" uses the converted voice as a microphone in Discord, games, Zoom or OBS (needs VB-Cable).
- Log tab: "Copy diagnostics" copies everything needed to find a problem.

Waveforms and motion
--------------------
- Songs and Library show the real waveform of every track. Click or drag on it to jump to that point.
- Settings tab: the background can move with the music (or the converted voice), the sidebar can animate, and all animations can be reduced or turned off.

New look, presets and settings
-------------------------------
- Presets tab: categories (Voice, Clean-up, Covers, Effects, Mine), search, favourites (star), an "Active" badge on the preset that matches your current settings, and Copy / Rename / Delete on your own presets.
- Settings tab: 8 colour themes (or "Follows my voice"), comfortable/compact density, waveform style, glass and film grain, performance profiles (Full / Balanced / Light),
  start tab (or "last used"), soft click sounds, Alt+1..0 to switch tabs (Alt+Enter start/stop, Alt+R record), hide delete confirmations, and backup/restore of all your settings.
- Layout: sidebar no longer clips, and on small windows it becomes an icon rail (or a bottom bar on very narrow ones).
- Loading screen: new design with real start-up stages; if something fails it shows the reason and a button to open the log.

- Settings > Fine tuning: text size, corner style, background style (Aurora / Spotlight / Plain), colour intensity, light that follows the cursor on cards, smooth tab transitions, button ripple.

Hardware (NVIDIA / AMD / Intel / CPU)
-----------------------------------
- Settings > Hardware: choose Automatic, NVIDIA, AMD / Intel or CPU only (applies on next start). The program shows what it found and what it is using.
- AMD and Intel graphics cards run through DirectML (experimental, slower than NVIDIA). On a PC without an NVIDIA card, the button "Install AMD / Intel support" installs it for you. Then restart.
- If an AMD card cannot run a model, the program switches to the CPU by itself and says so, instead of failing.
- Only one copy of the program can be open at a time.

Command palette and memory
--------------------------
- Ctrl+K opens a command palette: jump to any tab, apply any preset, start/stop, change theme, switch effects.
- Settings > Smart features: each voice model remembers its own pitch, formant, index and volume.

Notes
-----
- Now playing (Spotify, YouTube in a browser, any player) is read from Windows media controls: no accounts, no API keys, no Premium.
- Songs tab: add your own audio files (mp3, wav, flac, m4a, ogg) to convert them live or render and save the result.
- Music tab: press Convert and the app listens to the app that is playing (Spotify window, Spotify desktop, a browser...). No cable, no mixer.
- If the app does not start, the loading screen shows the reason; the full details are in server.log.
