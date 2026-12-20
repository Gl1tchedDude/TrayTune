# TrayTune

A lightweight music player that lives in your Windows system tray. Search and play
songs straight from YouTube, keep playlists, and control everything without a taskbar
window ever getting in the way.

<!-- ![screenshot](docs/screenshot.png) -->

## Features

- **Lives in the tray** — left-click the icon for the player, right-click for the menu.
- **Search & play** — search YouTube from inside the app and play instantly, or
  download a track (or a whole playlist) as MP3 with embedded cover art via ffmpeg.
- **Playlists, shuffle & repeat** — the usual controls, plus a small built-in
  visualizer and lyrics support.
- **Themes** — a Spotify-style dark theme by default, with other built-in themes and
  support for a custom color scheme.
- **Global hotkeys** — Alt + key shortcuts for play/pause, next/previous, volume,
  shuffle, repeat, search, and show/hide, so you never need to bring the window to the
  front.
- **Starts with Windows** (optional) — toggle it from the tray menu at any time.
- **Self-updating yt-dlp** — checks GitHub for newer releases and verifies them
  (SHA-256) before switching over, so playback keeps working as YouTube changes.
- **No admin rights needed** — installs to your own account only
  (`%LOCALAPPDATA%\Programs\TrayPlayer`).

## Install

Grab the latest **`Installer.exe`** from the [Releases](../../releases) page and run
it. That single file contains the whole app — no Python, no extra downloads. It will:

1. Install TrayTune to `%LOCALAPPDATA%\Programs\TrayPlayer`
2. Add a Start Menu shortcut (and an "Uninstall Tray Player" entry)
3. Ask whether to start automatically at sign-in
4. Launch TrayTune

> **Windows SmartScreen:** the exe is signed with a certificate generated and trusted
> on your own PC the first time you build it (see below), not a paid public
> certificate, so Windows may still show an "Unknown publisher" / SmartScreen prompt
> the very first time you run something new from this project. Choose **More info →
> Run anyway**. This is expected for small independent tools distributed this way.

### Uninstalling

Use **Uninstall Tray Player** in the Start Menu. It removes the app, its shortcuts,
its Start-with-Windows entry, and its local signing certificate. Your music files,
playlists and settings are left alone.

(Optional ffmpeg: drop `ffmpeg.exe` / `ffprobe.exe` next to the installed app or have it on path if you
want MP3 conversion and embedded cover art for downloads — otherwise streaming still
works without them.)

## Building from source

Requirements: Windows, [Python 3.10+](https://python.org).

```
git clone <this repo>
cd traytune
build.bat
```

`build.bat` creates a virtual environment, installs dependencies, generates the app
icon and version info, builds `TrayPlayer.exe` with PyInstaller into `dist\TrayPlayer`,
signs it with a locally-generated certificate, and installs/launches it on your own
machine — the same thing `Installer.exe` does, just run from source.

To produce the distributable `Installer.exe` for a GitHub release, run `build.bat`
first, then:

```
build_installer.bat
```

This packages `installer.py` into a single `dist\Installer.exe` that embeds a full
copy of whatever is currently in `dist\TrayPlayer`. That one file is everything you
need to attach to a release.

### Project structure

```
trayplayer.py        the app itself (PySide6 + yt-dlp)
make_assets.py        generates the .ico and version-info file used by the build
build.bat              builds + installs TrayTune from source (dev machine)
installer.py           the standalone installer app, embeds the built TrayTune
build_installer.bat    packages installer.py into dist\Installer.exe for releases
sign_local.ps1          creates/uses a local code-signing certificate
uninstall.bat           removes a from-source install (for dev machines)
requirements.txt        Python dependencies
```

## Notes

- TrayTune streams/downloads via [yt-dlp](https://github.com/yt-dlp/yt-dlp). Use it in
  line with YouTube's Terms of Service and applicable copyright law in your
  jurisdiction — this project is a player/client, not a license to redistribute
  copyrighted media.
- Everything installs and runs per-user; nothing is written outside your own account.

## License

MIT — see [LICENSE](LICENSE).
