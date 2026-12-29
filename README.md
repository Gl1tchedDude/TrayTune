<div align="center">

<h1>TrayTune</h1>

<p><b>A lightweight Windows system-tray music player — search, play, and download music without a taskbar window.</b></p>

<p>
  <a href="https://github.com/Gl1tchedDude/TrayTune/releases/latest"><img src="https://img.shields.io/github/v/release/Gl1tchedDude/TrayTune?style=flat&color=1ed760&labelColor=181818" alt="Latest Release" /></a>
  <a href="https://github.com/Gl1tchedDude/TrayTune/releases"><img src="https://img.shields.io/github/downloads/Gl1tchedDude/TrayTune/total?style=flat&color=1ed760&labelColor=181818" alt="Downloads" /></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078d4?style=flat&labelColor=181818" alt="Platform" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-1ed760?style=flat&labelColor=181818" alt="License" /></a>
</p>

<p>
  <a href="https://github.com/Gl1tchedDude/TrayTune/releases/latest"><img src="https://img.shields.io/badge/%E2%AC%87%EF%B8%8F_Download_Latest_Installer_(v1.1)-1ed760?style=flat&labelColor=1ed760" alt="Download Latest Installer" /></a>
</p>

<p>
  <a href="https://github.com/Gl1tchedDude/TrayTune/releases/latest">
    <img src="https://img.shields.io/badge/%E2%AC%87%EF%B8%8F_Download_Latest_Installer_(v1.1)-1ed760?style=for-the-badge&labelColor=1ed760" alt="Download Latest Installer" />
  </a>
</p>

<img src="docs/screenshots/demo.gif" alt="TrayTune Demo" width="700" />

</div>

---

## What's New in v1.1.0
- **Dock design (top center):** A compact tab (cover, title, equalizer bars, progress line) that animates open on hover or hotkey, hides during fullscreen apps unless opened via hotkey, and puts controls on the left 30% with clickable scrolling synced lyrics on the right 70%.
- **Smooth animations:** Crossfade open/close and smooth page transitions on all designs except Terminal.
- **In-window panels:** Theme colors, shortcuts, and listening metrics (beta) now open inside the player window at your chosen screen position instead of separate dialogs.
- **New editors & color wheel:** Redesigned theme color editor, shortcuts screen, and color picker with a color wheel.
- **Window position setting:** Anchor the corner player to any of the four screen corners.
- **New green app icon** (Spotify green remains the default color).
- **30-day auto-cleanup:** Downloads unused for 30 days are automatically deleted, except songs in the current queue.
- **Redesigned installer & uninstaller:** Custom title bar with Spotify green styling, options for **Start with Windows**, **Desktop shortcut**, and **View license**, plus an optional uninstaller toggle to delete settings and `Music\TrayTune` (off by default).
- **Removed:** Playlists feature.
- **Fixes:** Smoother mouse-wheel scrolling in lists, Dock equalizer bars no longer freeze or stay maxed out, analytics no longer crashes when reopened, and duplicate downloads from repeated clicks are prevented.

---

## Layouts
Choose from 6 designs — **Dock** (new in v1.1), plus **Classic**, **Visualizer**, **Vinyl**, **Poster**, and **Terminal**. All designs except Terminal include crossfade open/close and smooth page transitions.

| Dock (new) | Terminal | Classic | Visualizer | Vinyl | Poster |
| :---: | :---: | :---: | :---: | :---: | :---: |
| [docs/screenshots/dock.png] | [docs/screenshots/terminal.png] | [docs/screenshots/classic.png] | [docs/screenshots/visualizer.png] | [docs/screenshots/vinyl.png] | [docs/screenshots/poster.png] |

<details>
<summary><b>🎨 Color Themes (click to expand)</b></summary>

Default color is **Spotify green**, and you can edit colors with the built-in color picker and color wheel.

| Spotify | Orange | Blue | Green | Purple | Pink | White |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| [docs/screenshots/theme-spotify.png] | [docs/screenshots/theme-orange.png] | [docs/screenshots/theme-blue.png] | [docs/screenshots/theme-green.png] | [docs/screenshots/theme-purple.png] | [docs/screenshots/theme-pink.png] | [docs/screenshots/theme-white.png] |

</details>

---

## Features
- **System-tray player:** Lives quietly in the Windows tray with no taskbar window.
- **Dock mode:** Compact top-center tab with Queue (with song lengths) and Search expanding inside the dock, clickable synced lyrics to seek, and fullscreen auto-hide.
- **Four-corner positioning:** Place the popup window in any corner of the screen.
- **Synced lyrics & visualizer:** Scrolling synced lyrics and real-time audio equalizer/visualizer.
- **YouTube Music / YouTube search & downloads:** Search, play, and download tracks locally via `yt-dlp`.
- **Listening metrics (beta):** Built-in listening analytics opened directly inside the player window.
- **Windows media integration:** Works with Windows media overlay and media keys (SMTC), plus global hotkeys.
- **Smart storage cleanup:** Unused downloads are automatically deleted after 30 days (songs in the current queue are kept).

---

## Shortcuts

### Dock Mode
| Shortcut | Action |
| :--- | :--- |
| `Alt + 1` | Open / close Player |
| `Alt + 2` | Open / close Queue |
| `Alt + 3` | Open / close Search |
| `Esc` | Close Dock |

<details>
<summary><b>⌨️ Global Playback Shortcuts (default)</b></summary>

| Shortcut | Action |
| :--- | :--- |
| `Alt + P` | Play / Pause |
| `Alt + N` / `Alt + B` | Next / Previous track |
| `Alt + =` / `Alt + -` | Volume up / down |
| `Alt + M` | Mute |
| `Alt + S` / `Alt + R` | Shuffle / Repeat |
| `Alt + O` | Show / hide player |
| `Alt + /` | Search & Download |

Shortcuts can be viewed and edited in the in-window Shortcuts screen.

</details>

---

## Installation
1. Download **`Installer.exe`** from the [Releases page](https://github.com/Gl1tchedDude/TrayTune/releases/latest).
2. Run **`Installer.exe`** (Windows 10/11, **no admin rights required**).
   - *Unsigned build note:* Windows SmartScreen may show a warning on first launch. Click **More info → Run anyway** to proceed.
3. Optional setup choices:
   - **Start with Windows**
   - **Desktop shortcut**
   - **View license**

### Uninstalling
Use the built-in uninstaller. By default it keeps your music and settings, with an optional toggle to delete settings and the entire `Music\TrayTune` folder.

---

## Optional: MP3 Conversion (`ffmpeg`)
`ffmpeg.exe` and `ffprobe.exe` are **optional** and enable MP3 conversion. TrayTune detects them either:
- Available on your Windows **`PATH`**, or
- Placed alongside the build/install folder.

---

## Building from Source
Requirements: Windows 10/11 and Python. Main script: `traytune.py`.

1. Run `build.bat` to create the application build.
2. Run `build_installer.bat` to generate `dist\Installer.exe`.
3. *(Optional)* Add `ffmpeg.exe` and `ffprobe.exe` to your `PATH` or alongside the build for MP3 conversion.

---

## License
Released under the [MIT License](LICENSE).
