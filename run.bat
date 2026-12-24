@echo off
title AirIndx Flask Application
cd /d "%~dp0"

echo ====================================================
echo        AirIndx - Air Quality Analysis System
echo                (Python Flask Edition)
echo ====================================================
echo.

set PY_CMD=
where py.exe >nul 2>nul
if %errorlevel% equ 0 (
    set PY_CMD=py -3
) else (
    where python.exe >nul 2>nul
    if %errorlevel% equ 0 (
        set PY_CMD=python
    ) else if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
        set PY_CMD="%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    )
)

if "%PY_CMD%"=="" (
    echo [ERROR] Python was not found!
    echo Please install Python 3.10+ from https://www.python.org/
    pause
    exit /b 1
)

echo Using Python: %PY_CMD%
echo.
echo Installing / checking requirements...
%PY_CMD% -m pip install -r requirements.txt

echo.
echo ====================================================
echo Starting AirIndx Web Server on http://127.0.0.1:5000
echo Open http://127.0.0.1:5000 in your web browser!
echo Press Ctrl+C to stop.
echo ====================================================
echo.

%PY_CMD% app.py

pause
