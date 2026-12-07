@echo off
REM Build DBDClockOverlay.exe locally on Windows (Python 3.11+ required).
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name DBDClockOverlay ^
  --paths src --add-data "src/dbd_clock_overlay/maps.json;." --add-data "src/dbd_clock_overlay/map_outlines.json;." --add-data "src/dbd_clock_overlay/fonts;fonts" ^
  --collect-submodules winrt --hidden-import PIL.ImageTk --hidden-import pyaudiowpatch run.py
echo.
echo Built: dist\DBDClockOverlay.exe
