@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Build TrayTune version 1.1 Installer.exe

rem ===================================================================================
rem This does NOT build TrayTune by itself. It packages a separate, small Installer.exe
rem that carries whatever is in dist\TrayTune baked inside it - and if that folder
rem does not exist yet, it runs build.bat first to create it.
rem
rem Order of operations:
rem   1. This script checks whether TrayTune has already been built. If not, it calls
rem      build.bat for you, which creates dist\TrayTune\TrayTune.exe and
rem      assets\TrayTune.ico (and will ask you the usual build.bat questions).
rem   2. It then builds dist\Installer.exe from the current dist\TrayTune.
rem   3. Upload dist\Installer.exe to the GitHub release. That one file is everything
rem      a person needs: no Python, no pip, no PyInstaller on their machine.
rem ===================================================================================

if not exist "installer.py" (
    echo Missing file: installer.py
    goto :fail
)
if not exist "sign_local.ps1" (
    echo Missing file: sign_local.ps1
    goto :fail
)
if not exist "LICENSE" (
    echo Missing file: LICENSE
    echo The installer shows this license and needs you to accept it. Add LICENSE to this folder.
    goto :fail
)

rem only reuse an existing build if it really is version 1.1
if exist "dist\TrayTune\TrayTune.exe" if exist "assets\TrayTune.ico" findstr /b /c:"1.1.0" "dist\version.txt" >nul 2>nul && goto :have_build

echo TrayTune has not been built yet - running build.bat first...
echo.
if not exist "%~dp0build.bat" (
    echo Missing file: build.bat
    echo Put build.bat in this same folder, or build TrayTune yourself first.
    goto :fail
)
call "%~dp0build.bat"
if errorlevel 1 (
    echo.
    echo build.bat did not finish successfully, so there is nothing to package yet.
    goto :fail
)

cd /d "%~dp0"
if not exist "dist\TrayTune\TrayTune.exe" (
    echo dist\TrayTune\TrayTune.exe still was not found after running build.bat.
    goto :fail
)
if not exist "assets\TrayTune.ico" (
    echo assets\TrayTune.ico still was not found after running build.bat.
    goto :fail
)

echo.
echo TrayTune is built - continuing with the installer...
:have_build

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found and build.bat did not create one. Run build.bat first.
    goto :fail
)

call ".venv\Scripts\activate.bat" || goto :fail

echo Making sure PyInstaller is installed...
python -m pip install --upgrade pyinstaller || goto :fail

echo.
echo Closing a running copy if there is one...
taskkill /f /im Installer.exe >nul 2>nul

echo.
echo Building Installer.exe (embeds everything currently in dist\TrayTune)...
pyinstaller --noconfirm --clean --onefile --windowed --noupx --name Installer ^
    --icon "assets\TrayTune.ico" ^
    --add-data "dist\TrayTune;app" ^
    --add-data "assets\TrayTune.ico;." ^
    --add-data "LICENSE;." ^
    installer.py || goto :fail

echo.
echo Signing Installer.exe, so Windows knows who made it. If Windows asks about the certificate, click Yes.
copy /y "dist\Installer.exe" "dist\Installer.exe.unsigned" >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sign_local.ps1" -Target "dist\Installer.exe" -Subject "CN=Tray Tune"
if errorlevel 1 (
    echo Signing did not complete - keeping the unsigned build. It works the same.
    copy /y "dist\Installer.exe.unsigned" "dist\Installer.exe" >nul
)
del "dist\Installer.exe.unsigned" >nul 2>nul

echo.
echo Done: TrayTune version 1.1 - dist\Installer.exe
echo That is the one file to attach to the GitHub release.
pause
exit /b 0

:fail
echo.
echo BUILD FAILED.
pause
exit /b 1
