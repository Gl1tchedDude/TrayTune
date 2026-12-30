@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Build TrayTune 1.1 Installer.exe

rem Builds dist\Installer.exe: a small native Windows program carrying the compressed app.
rem It uses the C# compiler and compressor that are already part of Windows.

for %%F in (build.bat Setup.cs slim_build.py sign_local.ps1 LICENSE) do if not exist "%%F" (
    echo Missing file: %%F
    goto :fail
)

set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" set "CSC=%WINDIR%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not exist "%CSC%" (
    echo The Windows C# compiler was not found. Enable .NET Framework 4.x in Windows Features.
    goto :fail
)

echo Building the app...
call "%~dp0build.bat" || goto :fail
cd /d "%~dp0"
call ".venv\Scripts\activate.bat" || goto :fail

set "REFS=/r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll"
if not exist "build" mkdir build

echo.
echo Compressing...
python slim_build.py pack "dist\TrayTune" "build\payload.cab" || goto :fail

echo Compiling the uninstaller and installer...
"%CSC%" /nologo /nowarn:414,169 /optimize+ /target:winexe /define:UNINSTALL /win32icon:assets\TrayTune.ico %REFS% /out:build\uninstaller.exe Setup.cs || goto :fail
"%CSC%" /nologo /nowarn:414,169 /optimize+ /target:winexe /win32icon:assets\TrayTune.ico %REFS% /resource:build\payload.cab,payload /resource:build\uninstaller.exe,uninstaller /resource:LICENSE,license /out:dist\Installer.exe Setup.cs || goto :fail

echo.
echo Signing. If Windows asks about the certificate, click Yes.
copy /y "dist\Installer.exe" "build\Installer.unsigned" >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sign_local.ps1" -Target "dist\Installer.exe" -Subject "CN=Tray Tune"
if errorlevel 1 copy /y "build\Installer.unsigned" "dist\Installer.exe" >nul

echo.
for %%A in ("dist\Installer.exe") do echo Done: dist\Installer.exe  (%%~zA bytes)
pause
exit /b 0

:fail
echo.
echo BUILD FAILED.
pause
exit /b 1
