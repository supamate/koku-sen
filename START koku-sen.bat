@echo off
rem Double-click this (keep it next to koku_sen.pyw). It installs what the macro
rem needs the first time, checks it works, then starts it. A black window with
rem text is normal - read it if something goes wrong.
cd /d "%~dp0"
title koku-sen - setup

set "PY="
py -3 -c "import sys" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>&1 && set "PY=python"
if not defined PY (
    echo.
    echo  Python is not installed.
    echo  Get it from https://www.python.org/downloads/  and in the installer TICK
    echo  "Add python.exe to PATH" ^(bottom of the first screen^), then run this again.
    echo.
    pause
    exit /b 1
)
echo Using: %PY%
%PY% --version

%PY% -c "import numpy, dxcam, tkinter" >nul 2>&1
if errorlevel 1 (
    echo.
    echo Installing numpy + dxcam ^(first time only, takes a minute^)...
    %PY% -m pip install --user --upgrade numpy dxcam
    %PY% -c "import numpy, dxcam, tkinter" >nul 2>&1
    if errorlevel 1 (
        echo.
        echo  Install FAILED - send a screenshot of this window.
        %PY% -c "import numpy, dxcam, tkinter"
        pause
        exit /b 1
    )
)

echo.
echo Checking the macro...
%PY% koku_sen.pyw --selftest
if errorlevel 1 (
    echo.
    echo  Self-test FAILED - send a screenshot of this window.
    pause
    exit /b 1
)
if /i "%~1"=="test" exit /b 0

echo.
echo Starting the macro. Nothing pops up: a dark-red icon shows up by the clock.
echo To close it: Ctrl+Shift+F10, or right-click the dark-red icon -^> Exit.
echo Problems get written to koku_sen_errors.log.
if "%PY%"=="py -3" (start "" pyw -3 koku_sen.pyw) else (start "" pythonw koku_sen.pyw)
timeout /t 8
