@echo off
rem Builds dist\BadgeStudio.exe (double-click app, no terminal needed to run it).
cd /d "%~dp0"
py -m pip install pyinstaller
py -m PyInstaller --noconfirm BadgeStudio.spec
echo.
echo Done: %~dp0dist\BadgeStudio.exe
pause
