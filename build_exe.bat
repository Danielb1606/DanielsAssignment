@echo off
rem Builds DanielsMacroRecorder.exe. Needs Python installed on this PC (only for building).
cd /d "%~dp0"
echo Installing build tools...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt pyinstaller || goto :fail
echo Building...
python -m PyInstaller --onefile --windowed --name DanielsMacroRecorder --icon assets/icon.ico --add-data "assets;assets" --hidden-import macros --hidden-import macro_ui --hidden-import themes --hidden-import setup_io ^
  --collect-submodules pynput --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 ^
  daniels_assignment.py || goto :fail
echo.
echo Done: %~dp0dist\DanielsMacroRecorder.exe
echo You can copy that .exe anywhere; it saves its calibration in a folder next to itself.
pause
exit /b 0
:fail
echo.
echo Build failed - see the messages above.
pause
exit /b 1
