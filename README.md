# TrayTune 1.1

A music player that lives in the Windows system tray. It plays your local songs, searches and downloads
from YouTube Music, and shows synced lyrics.

## Install
Download `Installer.exe` from the release and run it. No admin rights or Python needed.

## Features in 1.1
- Dock design at the top of the screen, with scrolling lyrics, queue, playlists and search
- Playlists that play separately from your queue; downloads go to whichever is playing
- Downloads in no queue or playlist, and not played, are deleted after 7 days
- Page transitions, theme colour wheel, and shortcuts inside the small window
- Smaller, faster-opening native installer

## Build it yourself
Windows with Python 3.10 or newer: run `build_installer.bat` (it runs `build.bat` first).
The result is `dist\Installer.exe`. MP3 conversion needs ffmpeg on PATH.

## Licence
MIT, see `LICENSE`.
