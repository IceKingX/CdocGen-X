@echo off
rem Build the executables with PyInstaller:
rem   dist\cdocgen-gui.exe                  desktop window program (cdocgen-gui.spec)
rem The command line tools (cdocgen.spec -> dist\cdocgen.exe, dist\cdoctool.exe) are NOT built
rem anymore; an older copy may still be in dist (the e2e test uses cdocgen.exe as its baseline).
rem To build them again, run:  build\venv\Scripts\python.exe -m PyInstaller --noconfirm --clean cdocgen.spec
rem The user manual is README.cdocgen-gui.html only (images embedded); copy it to dist as well.
rem A private virtualenv is created in build\venv on first run.
setlocal
cd /d "%~dp0"

set PY=build\venv\Scripts\python.exe
if not exist "%PY%" (
    echo [build_exe] creating virtualenv in build\venv ...
    python -m venv build\venv || goto :failed
)
rem pillow: the desktop program draws flowcharts to PNG with it
rem python-docx: the desktop program fills the Word template when writing a .docx document
rem pywin32: it drives the installed Visio to turn each flowchart into an editable Visio object
"%PY%" -m pip install ply click pyyaml pyinstaller pillow python-docx pywin32 || goto :failed

"%PY%" -m PyInstaller --noconfirm --clean cdocgen-gui.spec || goto :failed

rem copy of the HTML manual, so that dist can be handed out as a whole
if exist dist\doc rmdir /s /q dist\doc
if exist dist\README.cdocgen-gui.md del /f /q dist\README.cdocgen-gui.md >nul 2>&1
if exist README.cdocgen-gui.html copy /y README.cdocgen-gui.html dist\ >nul || goto :failed

echo.
echo [build_exe] done:
echo     dist\cdocgen-gui.exe
echo     dist\README.cdocgen-gui.html
exit /b 0

:failed
echo [build_exe] FAILED
exit /b 1
