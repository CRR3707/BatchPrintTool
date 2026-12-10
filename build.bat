@echo off
setlocal
cd /d "%~dp0"
tasklist /FI "IMAGENAME eq BatchPrintTool.exe" 2>nul | find /I "BatchPrintTool.exe" >nul
if not errorlevel 1 (
    echo Please close the running BatchPrintTool.exe before building.
    exit /b 1
)
if exist "..\.venv\Scripts\python.exe" (
    set PY=..\.venv\Scripts\python.exe
) else (
    set PY=python
)

"%PY%" -m PyInstaller --noconfirm --clean --windowed --onefile ^
  --name BatchPrintTool ^
  --icon "..\packaging\app.ico" ^
  --hidden-import win32com ^
  --hidden-import win32com.client ^
  --hidden-import pythoncom ^
  --hidden-import pywintypes ^
  --hidden-import win32timezone ^
  --add-data "docs\qr.png;donation" ^
  main.py

if errorlevel 1 (
    echo.
    echo Build failed. Install PyInstaller first:
    echo   "..\.venv\Scripts\python.exe" -m pip install pyinstaller
    exit /b 1
)
echo.
echo Built: %CD%\dist\BatchPrintTool.exe
endlocal
