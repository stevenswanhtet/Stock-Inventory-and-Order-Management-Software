@echo off
REM Builds the Windows app and (if Inno Setup is installed) the installer.
REM Run from the repository root:  packaging\build_windows.bat
setlocal
if not exist .venv (
    py -3.12 -m venv .venv || python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements-dev.txt || goto :error
python -m pytest -q || goto :error
pyinstaller packaging\ecl_inventory.spec --noconfirm || goto :error
echo.
echo App folder: dist\EucalyptusInventory\EucalyptusInventory.exe

where iscc >nul 2>nul
if %errorlevel%==0 (
    iscc packaging\installer.iss || goto :error
    echo Installer: packaging\Output\
) else if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" (
    "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" packaging\installer.iss || goto :error
    echo Installer: packaging\Output\
) else (
    echo Inno Setup not found - skipping installer. Get it from https://jrsoftware.org/isinfo.php
)
exit /b 0

:error
echo Build failed.
exit /b 1
