@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Build and install TrayTune version 1.1

rem ===== settings you may edit =====================================================
rem Name shown as the publisher (Task Manager, Startup apps, file Properties):
set "APP_PUBLISHER=Tray Tune"
set "APP_VERSION=1.1.0"
rem --onedir = a folder (starts fast, fewer antivirus false alarms).  --onefile = one exe (slower start).
set "MODE=--onedir"
set "INCLUDE_FFMPEG=0"
rem =================================================================================

set "INSTALL=%LOCALAPPDATA%\Programs\TrayTune"
set "OUT=%~dp0dist\TrayTune"
if /i "%MODE%"=="--onefile" set "OUT=%~dp0dist"
set "EXE=%OUT%\TrayTune.exe"

rem ---- check that everything this script needs is next to it ------------------
set "MISSING="
if not exist "traytune.py" (
    echo Missing file: traytune.py
    set "MISSING=1"
)
if not exist "slim_build.py" (
    echo Missing file: slim_build.py
    set "MISSING=1"
)
if not exist "make_assets.py" (
    echo Missing file: make_assets.py
    set "MISSING=1"
)
if not exist "sign_local.ps1" (
    echo Missing file: sign_local.ps1
    set "MISSING=1"
)
if defined MISSING (
    echo.
    echo Put ALL the downloaded files in the same folder as build.bat, then run it again.
    goto :fail
)

rem requirements.txt is the list of packages to install. If it is missing, write the standard one.
if exist "requirements.txt" goto :have_requirements
echo requirements.txt was not found - creating the standard one.
(
    echo PySide6^>=6.6,^<7
    echo yt-dlp
    echo mutagen
    echo winrt-runtime; sys_platform == "win32"
    echo winrt-Windows.Foundation; sys_platform == "win32"
    echo winrt-Windows.Foundation.Collections; sys_platform == "win32"
    echo winrt-Windows.Storage; sys_platform == "win32"
    echo winrt-Windows.Storage.Streams; sys_platform == "win32"
    echo winrt-Windows.Media; sys_platform == "win32"
    echo winrt-Windows.Media.Playback; sys_platform == "win32"
    echo winrt-Windows.Media.Core; sys_platform == "win32"
    echo winrt-Windows.Media.Casting; sys_platform == "win32"
    echo winrt-Windows.Media.MediaProperties; sys_platform == "win32"
    echo winrt-Windows.Media.Audio; sys_platform == "win32"
    echo winrt-Windows.Media.Render; sys_platform == "win32"
    echo winrt-Windows.Media.Devices; sys_platform == "win32"
    echo winrt-Windows.Media.Protection; sys_platform == "win32"
    echo winrt-Windows.Devices.Enumeration; sys_platform == "win32"
    echo winrt-Windows.Graphics.DirectX.Direct3D11; sys_platform == "win32"
    echo winrt-Windows.Graphics.Imaging; sys_platform == "win32"
    echo winrt-Windows.Storage.FileProperties; sys_platform == "win32"
    echo winrt-Windows.Networking; sys_platform == "win32"
    echo winrt-Windows.Data.Json; sys_platform == "win32"
    echo winrt-Windows.ApplicationModel.Core; sys_platform == "win32"
) > requirements.txt
:have_requirements

where py >nul 2>nul
if errorlevel 1 (
    echo Python launcher "py" not found. Install Python 3.10+ from python.org.
    goto :fail
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    py -3 -m venv .venv || goto :fail
)
call ".venv\Scripts\activate.bat" || goto :fail

echo Installing dependencies (pulls the latest yt-dlp)...
python -m pip install --upgrade pip || goto :fail
python -m pip install --upgrade -r requirements.txt pyinstaller || goto :fail

echo.
echo Making the icon and the program details...
python make_assets.py --publisher "%APP_PUBLISHER%" --version "%APP_VERSION%" || goto :fail

echo.
echo Closing a running copy if there is one...
taskkill /f /im TrayTune.exe >nul 2>nul

echo.
echo Building TrayTune version 1.1...
pyinstaller --noconfirm --clean %MODE% --windowed --noupx --name TrayTune ^
    --icon "assets\TrayTune.ico" --version-file "assets\version_info.txt" ^
    --collect-submodules yt_dlp ^
    --exclude-module numpy --exclude-module tkinter --exclude-module unittest --exclude-module pydoc ^
    --exclude-module sqlite3 --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick ^
    traytune.py || goto :fail
python slim_build.py prune "%OUT%" || goto :fail
start "" /wait "%EXE%" --selftest
if errorlevel 1 (
    echo The trimmed app did not start.
    goto :fail
)
> "dist\version.txt" echo %APP_VERSION%

rem ffmpeg adds well over 100 MB and is only needed for MP3 conversion. Set INCLUDE_FFMPEG=1 above to ship it.
if "%INCLUDE_FFMPEG%"=="1" if exist ffmpeg.exe copy /y ffmpeg.exe "%OUT%\" >nul
if "%INCLUDE_FFMPEG%"=="1" if exist ffprobe.exe copy /y ffprobe.exe "%OUT%\" >nul

echo.
echo Signing, so Windows knows who made it. If Windows asks about the certificate, click Yes.
copy /y "%EXE%" "%EXE%.unsigned" >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sign_local.ps1" -Target "%EXE%" -Subject "CN=%APP_PUBLISHER%"
if errorlevel 1 (
    echo Signing did not complete - keeping the unsigned build. It works the same.
    copy /y "%EXE%.unsigned" "%EXE%" >nul
) else (
    start "" /wait "%EXE%" --selftest
    if errorlevel 1 (
        echo The signed copy did not start - using the unsigned build instead.
        copy /y "%EXE%.unsigned" "%EXE%" >nul
    )
)
del "%EXE%.unsigned" >nul 2>nul

echo.
echo Installing to %INSTALL% ...
robocopy "%OUT%" "%INSTALL%" /MIR /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :fail
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath (Join-Path $env:LOCALAPPDATA 'Programs\TrayTune') -Recurse -File | Unblock-File"

echo Adding a Start Menu entry...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t = Join-Path $env:LOCALAPPDATA 'Programs\TrayTune\TrayTune.exe'; $s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) 'Tray Tune.lnk')); $s.TargetPath = $t; $s.WorkingDirectory = Split-Path $t; $s.Description = 'Tray Tune'; $s.Save()"

echo.
choice /c YN /m "Start Tray Tune automatically when you sign in to Windows"
if errorlevel 2 goto :no_autostart
start "" /wait "%INSTALL%\TrayTune.exe" --enable-autostart
if errorlevel 1 (
    echo Could not switch on Start with Windows - you can do it from the tray menu.
) else (
    echo Start with Windows is ON.
)
:no_autostart

start "" "%INSTALL%\TrayTune.exe"

echo.
echo Done. TrayTune version 1.1 is installed in %INSTALL% and running in the system tray.
echo To remove everything later, run uninstall.bat.
pause
exit /b 0

:fail
echo.
echo BUILD FAILED.
pause
exit /b 1
