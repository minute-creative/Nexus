@echo off
setlocal EnableDelayedExpansion

echo ============================================================
echo   Nexus Build Script
echo   Builds: PyInstaller bundle + Inno Setup installer
echo ============================================================
echo.

:: ── 1. Install / upgrade build deps ──────────────────────────
echo [1/4] Installing Python dependencies...
pip install --upgrade pyinstaller pillow sentence-transformers pypdf python-docx
if errorlevel 1 ( echo ERROR: pip install failed & pause & exit /b 1 )

pip install -r requirements.txt
if errorlevel 1 ( echo ERROR: requirements install failed & pause & exit /b 1 )

:: ── 2. Regenerate icon (optional, needs display) ─────────────
:: python ui\app_icon.py
:: Falls back to existing ui\assets\icon.ico if the above is skipped

:: ── 3. PyInstaller – one-folder bundle ───────────────────────
echo.
echo [2/4] Running PyInstaller (nexus.spec)...
pyinstaller nexus.spec --noconfirm --clean
if errorlevel 1 ( echo ERROR: PyInstaller failed & pause & exit /b 1 )

echo.
echo [3/4] PyInstaller bundle ready: dist\Nexus\

:: ── 4. Inno Setup installer ──────────────────────────────────
echo.
echo [4/4] Building installer with Inno Setup...

:: Try default install paths
set ISCC=
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe"      set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"

if "!ISCC!"=="" (
    echo WARNING: Inno Setup 6 not found. Skipping installer creation.
    echo   Download from: https://jrsoftware.org/isinfo.php
    echo   Then re-run this script or run manually:
    echo     iscc installer\nexus_setup.iss
) else (
    "!ISCC!" installer\nexus_setup.iss
    if errorlevel 1 ( echo ERROR: Inno Setup failed & pause & exit /b 1 )
    echo.
    echo Installer ready: dist\Nexus-1.0.0-Setup.exe
)

echo.
echo ============================================================
echo   BUILD COMPLETE
echo   Bundle  : dist\Nexus\Nexus.exe
echo   Installer: dist\Nexus-1.0.0-Setup.exe  (if Inno Setup found)
echo ============================================================
pause
