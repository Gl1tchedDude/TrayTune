<div align="center">

<h1>TrayTune</h1>

<p><b>A lightweight Windows system-tray music player — play local songs, search and download from YouTube Music, and view synced lyrics without a taskbar window.</b></p>

<p>
  <a href="https://github.com/Gl1tchedDude/TrayTune/releases/latest"><img src="https://img.shields.io/github/v/release/Gl1tchedDude/TrayTune?style=flat&color=1ed760&labelColor=181818" alt="Latest Release" /></a>
  <a href="https://github.com/Gl1tchedDude/TrayTune/releases"><img src="https://img.shields.io/github/downloads/Gl1tchedDude/TrayTune/total?style=flat&color=1ed760&labelColor=181818" alt="Downloads" /></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078d4?style=flat&labelColor=181818" alt="Platform" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-1ed760?style=flat&labelColor=181818" alt="License" /></a>
</p>

<p>
  <a href="https://github.com/Gl1tchedDude/TrayTune/releases/latest"><img src="https://img.shields.io/badge/%E2%AC%87%EF%B8%8F_Download_TrayTune-1ed760?style=flat&labelColor=1ed760" alt="Download TrayTune" /></a>
</p>

</div>

## Features
- **System-tray player:** Lives quietly in the Windows tray with no taskbar window, and supports four-corner window positioning.
- **6 switchable designs:** **Dock** (top-center hover tab with controls on the left, scrolling synced lyrics on the right, plus queue, playlists, and search inside it), **Classic**, **Visualizer**, **Vinyl**, **Poster**, and **Terminal**. All designs except Terminal include crossfade open/close and smooth page transitions.
- **Playlists & Queue:** Playlists appear as pills on the Queue tab with inline create/delete and **Add to** menus (including for downloaded files). Playing a playlist never changes your queue.
- **Search & Downloads:** Search and download from YouTube Music via `yt-dlp`. Downloads go to whatever is currently playing (queue or playlist), with no duplicates within a single list.
- **Customization & Listening Metrics:** Spotify green default theme with presets (`Spotify`, `Orange`, `Blue`, `Green`, `Purple`, `Pink`, `White`), a built-in color editor with a color wheel, shortcut editor, and listening metrics (beta) — all opening inside the small player window.
- **Windows media integration:** Works with Windows media overlay and media keys (SMTC) plus global `Alt + key` shortcuts.

## Storage & 7-Day Cleanup
> **Important:** TrayTune automatically deletes unused audio files placed **directly inside `Music\TrayTune`**. Any audio file there that is not in your queue, not in any playlist, and has not been played for **7 days** will be removed automatically. Keep permanent files inside a playlist, your queue, or another folder.

## Shortcuts
Global shortcuts use **`Alt + key`** (customizable in the in-window Shortcuts screen):

| Shortcut | Action |
| :--- | :--- |
| `Alt + 1` / `Alt + 2` / `Alt + 3` | Open Playing / Queue / Search tab |
| `Alt + P` | Play / Pause |
| `Alt + N` / `Alt + B` | Next / Previous track |
| `Alt + =` / `Alt + -` | Volume up / down |
| `Alt + M` | Mute |
| `Alt + S` / `Alt + R` | Shuffle / Repeat |
| `Alt + O` | Show / hide player |
| `Alt + /` | Search & Download |

## Install
1. Download **`Installer.exe`** from the [Releases page](https://www.google.com/search?q=https%3A%2F%2Fgithub.com%2FGl1tchedDude%2FTrayTune%2Freleases%2Flatest) and run it.
2. Windows 10/11 — no admin rights or Python required. Setup options include **Start TrayTune automatically with Windows**, **Create Desktop shortcut**, and **View license agreement**.
   - *Unsigned build note:* Windows SmartScreen may show a warning on first launch — click **More info → Run anyway** to continue.
3. The uninstaller keeps your settings and music by default, with an optional checkbox to delete settings and everything in `Music\TrayTune`.

## Optional: FFmpeg (for MP3 Conversion)
FFmpeg is not bundled by default. Without it, downloads keep their original format (usually M4A) and covers are not embedded. If FFmpeg is available on your Windows `PATH`, TrayTune uses it automatically for MP3 conversion.

To install FFmpeg manually:
```powershell
winget install -e --id Gyan.FFmpeg
```
Then restart TrayTune (if it still isn't found, sign out of Windows and sign back in so `PATH` refreshes).

## Roadmap
- Optional **"Install FFmpeg"** action that adds FFmpeg to `PATH` only after the user agrees.

## Build It Yourself
Requirements: Windows with Python 3.10 or newer (uses Windows' built-in .NET Framework `csc.exe` and `makecab`).

1. Run **`build_installer.bat`** (it automatically runs `build.bat` first).
2. Output: **`dist\Installer.exe`**.

Key files:
- `traytune.py` — main app
- `Setup.cs` — native C# installer and uninstaller (compiled with `/define:UNINSTALL` for the uninstaller)
- `slim_build.py` — trims unused Qt/Python files (`prune`) and packs the app with LZX compression (`pack`)
- `make_assets.py` — generates the green icon and exe version info
- `sign_local.ps1` — optional local-only self-signing for your own Windows account
- `uninstall.bat` — command-line uninstaller for local `build.bat` installs

## License
MIT, see [LICENSE](https://www.google.com/search?q=LICENSE).
