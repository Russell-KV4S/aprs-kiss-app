@echo off
rem Start APRS GPX Mover (Windows): makes its Python environment (.venv) the first time, installs it again when
rem pyproject.toml changed, then starts it. Arguments go to the program (run.bat race.gpx, run.bat --web).
rem run.bat --rebuild makes the environment again from scratch. Needs Python 3.10+ (python.org, with the py launcher).
setlocal
cd /d "%~dp0"
set VENV=.venv
set STAMP=%VENV%\.installed

rem the arguments, but --rebuild (%* would keep it: shift does not change %*)
set ARGS=
set REBUILD=
:args
if "%~1"=="" goto args_done
if "%~1"=="--rebuild" (set REBUILD=1) else (set ARGS=%ARGS% %1)
shift
goto args
:args_done
if defined REBUILD rmdir /s /q "%VENV%" 2>nul

if not exist "%VENV%\Scripts\python.exe" (
    py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>nul
    if errorlevel 1 (
        echo Python 3.10 or newer is needed: https://www.python.org/downloads/ ^(with the py launcher^)
        exit /b 1
    )
    echo Making the environment...
    py -3 -m venv "%VENV%" || exit /b 1
)

rem what to install: the window; the web page too when asked for (--web) or installed once already
set EXTRA=desktop
if exist "%STAMP%" findstr /c:"web" "%STAMP%" >nul && set EXTRA=desktop,web
echo.%ARGS% | findstr /c:"--web" >nul && set EXTRA=desktop,web

rem installed again when pyproject.toml changed since the last install (its date and size in the stamp)
for %%F in (pyproject.toml) do set WANT=%EXTRA% %%~tF %%~zF
set HAVE=
if exist "%STAMP%" set /p HAVE=<"%STAMP%"
if not "%HAVE%"=="%WANT%" (
    echo Installing ^(the first time takes a while^)...
    "%VENV%\Scripts\python.exe" -m pip install --quiet --upgrade pip
    "%VENV%\Scripts\python.exe" -m pip install --quiet -e ".[%EXTRA%]" || exit /b 1
    >"%STAMP%" echo %WANT%
)

"%VENV%\Scripts\aprs-gpx-mover.exe"%ARGS%
