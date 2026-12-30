&lt;div align=&quot;center&quot;&gt;
&lt;h1&gt;TrayTune&lt;/h1&gt;
&lt;p&gt;&lt;b&gt;A music player that lives in the Windows system tray. Play local songs, search and download from YouTube Music, and view synced lyrics without a taskbar window.&lt;/b&gt;&lt;/p&gt;
&lt;p&gt;
  &lt;a href=&quot;https://github.com/Gl1tchedDude/TrayTune/releases/latest&quot;&gt;&lt;img src=&quot;https://img.shields.io/github/v/release/Gl1tchedDude/TrayTune?style=flat&amp;color=1ed760&amp;labelColor=181818&quot; alt=&quot;Latest Release&quot; /&gt;&lt;/a&gt;
  &lt;a href=&quot;https://github.com/Gl1tchedDude/TrayTune/releases&quot;&gt;&lt;img src=&quot;https://img.shields.io/github/downloads/Gl1tchedDude/TrayTune/total?style=flat&amp;color=1ed760&amp;labelColor=181818&quot; alt=&quot;Downloads&quot; /&gt;&lt;/a&gt;
  &lt;img src=&quot;https://img.shields.io/badge/platform-Windows%2010%2F11-0078d4?style=flat&amp;labelColor=181818&quot; alt=&quot;Platform&quot; /&gt;
  &lt;a href=&quot;LICENSE&quot;&gt;&lt;img src=&quot;https://img.shields.io/badge/license-MIT-1ed760?style=flat&amp;labelColor=181818&quot; alt=&quot;License&quot; /&gt;&lt;/a&gt;
&lt;/p&gt;
&lt;p&gt;
  &lt;a href=&quot;https://github.com/Gl1tchedDude/TrayTune/releases/latest&quot;&gt;&lt;img src=&quot;https://img.shields.io/badge/%E2%AC%87%EF%B8%8F_Download_TrayTune_v1.1-1ed760?style=flat&amp;labelColor=1ed760&quot; alt=&quot;Download TrayTune v1.1&quot; /&gt;&lt;/a&gt;
&lt;/p&gt;
&lt;/div&gt;
## What's New in 1.1
- **Dock design (top center):** Controls on the left, scrolling synced lyrics on the right, with queue, playlists, and search built inside it.
- **Playlists:** Shown as pills on the Queue tab, with inline create and delete plus **Add to** menus (including for downloaded files). Playing a playlist never changes your queue.
- **Smarter downloads:** Downloads go into whatever is currently playing (queue or playlist), with no duplicates within a single list.
- **7-day unused download cleanup:** Audio files directly inside `Music\TrayTune` that are in no queue or playlist, and have not been played, are deleted after **7 days** (changed from 30).
- **Redesigned screens:** Updated queue, search, theme color, color picker (with color wheel), and shortcut screens. Theme colors, shortcuts, and listening metrics open inside the small player window.
- **Animations & look:** Crossfade open/close and page transitions (all designs except Terminal), Spotify green app icon, and a four-corner window position setting.
- **Slimmer build:** `numpy` removed and unused Qt components trimmed (`slim_build.py`).
- **Native C# installer & uninstaller:** Replaced `installer.py` and `Installer.spec` with `Setup.cs`, compiled using Windows' built-in C# compiler.
## Designs & Themes
Choose from 6 designs:
- **Dock** — top-center hover tab with controls, scrolling synced lyrics, queue, playlists, and search inside it.
- **Classic**, **Visualizer**, **Vinyl**, **Poster**, and **Terminal** (default).
All designs except **Terminal** use crossfade open/close and smooth page transitions. The default theme is **Spotify green**, with presets (`Spotify`, `Orange`, `Blue`, `Green`, `Purple`, `Pink`, `White`) and a built-in color editor with a color wheel.
## Storage & 7-Day Cleanup
> **Important:** TrayTune automatically checks audio files placed **directly inside `Music\TrayTune`**. Any audio file there that is not in your queue, not in any playlist, and has not been played for **7 days** will be deleted automatically. Keep permanent files inside a playlist, your queue, or a different folder.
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
1. Download **`Installer.exe`** from the [v1.1 release](https://www.google.com/search?q=https%3A%2F%2Fgithub.com%2FGl1tchedDude%2FTrayTune%2Freleases%2Flatest) and run it.
2. No admin rights or Python required. Setup options include **Start TrayTune automatically with Windows**, **Create Desktop shortcut**, and **View license agreement**.
   - *Unsigned build note:* Windows SmartScreen may show a warning on first launch — click **More info → Run anyway** to continue.
3. The uninstaller keeps your settings and music by default, with an optional checkbox to delete settings and everything in `Music\TrayTune`.
## Optional: FFmpeg (for MP3 Conversion)
FFmpeg is **not bundled by default** (`INCLUDE_FFMPEG=0` in `build.bat`). Without it, downloads keep their original format (usually M4A) and covers are not embedded. If FFmpeg is available on your Windows `PATH`, TrayTune uses it automatically for MP3 conversion.
To install FFmpeg manually:
```powershell
winget install -e --id Gyan.FFmpeg
```
Then restart TrayTune (if it still isn't found, sign out of Windows and sign back in so `PATH` refreshes).
## Roadmap
- Optional **"Install FFmpeg"** action that adds FFmpeg to `PATH` only after the user agrees *(planned for a later version, not in 1.1)*.
## Build It Yourself
Requirements: Windows with Python 3.10 or newer (uses Windows' built-in .NET Framework `csc.exe` and `makecab`).
1. Run **`build_installer.bat`** (it automatically runs `build.bat` first).
2. Output: **`dist\Installer.exe`**.
Key build files:
- `traytune.py` — main app
- `Setup.cs` — native C# installer and uninstaller (compiled with `/define:UNINSTALL` for the uninstaller)
- `slim_build.py` — trims unused Qt/Python files (`prune`) and packs the app with LZX compression (`pack`)
- `make_assets.py` — generates the green icon and exe version info
- `sign_local.ps1` — optional local-only self-signing for your own Windows account
- `uninstall.bat` — command-line uninstaller for local `build.bat` installs
*(Removed from source: `installer.py`, `Installer.spec`, and the auto-generated `TrayTune.spec`.)*
## License
MIT, see [LICENSE](https://www.google.com/search?q=LICENSE).