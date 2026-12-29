@echo off
setlocal EnableExtensions
title Uninstall TrayTune version 1.1

echo This removes TrayTune version 1.1 from this PC:
echo   - the program in %LOCALAPPDATA%\Programs\traytune
echo   - its Start Menu entry and its Start with Windows entry
echo   - the signing certificate that build.bat created for your account
echo Your music, playlists and settings are NOT deleted.
echo.
choice /c YN /m "Continue"
if errorlevel 2 exit /b 0

taskkill /f /im traytune.exe >nul 2>nul

reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v traytune /f >nul 2>nul
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run" /v traytune /f >nul 2>nul

rd /s /q "%LOCALAPPDATA%\Programs\traytune" >nul 2>nul

powershell -NoProfile -ExecutionPolicy Bypass -Command "Remove-Item (Join-Path ([Environment]::GetFolderPath('Programs')) 'Tray Tune.lnk') -ErrorAction SilentlyContinue"

echo.
echo Removing the signing certificate. If Windows asks to delete it from the trusted store, click Yes.
powershell -NoProfile -ExecutionPolicy Bypass -Command "foreach ($s in 'My','Root','TrustedPublisher') { Get-ChildItem ('Cert:\CurrentUser\' + $s) | Where-Object { $_.FriendlyName -eq 'Tray Tune local signing' } | Remove-Item -ErrorAction SilentlyContinue }"

echo.
echo Done.
pause
exit /b 0
