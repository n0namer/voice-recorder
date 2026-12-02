@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"

where py >nul 2>nul
if not errorlevel 1 (
  set "PYTHON_CMD=py -3"
  goto preflight
)
where python >nul 2>nul
if not errorlevel 1 (
  set "PYTHON_CMD=python"
  goto preflight
)
echo Python 3 not found. Trying automatic per-user installation...
where winget >nul 2>nul
if errorlevel 1 goto python_missing
winget install --id Python.Python.3.13 --exact --scope user --silent --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto python_missing
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
  set PYTHON_CMD="%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
  goto preflight
)
where py >nul 2>nul
if not errorlevel 1 (
  set "PYTHON_CMD=py -3"
  goto preflight
)
goto python_missing

:preflight
echo.
echo === SAFETY PREFLIGHT: microphone background-start regression tests ===
%PYTHON_CMD% -m unittest discover -s tests -p test_mic_start_policy.py -v
if errorlevel 1 (
  echo.
  echo BLOCKED: microphone-start safety contract failed. Setup/build/install will not run.
  exit /b 1
)
echo.
if /I "%~1"=="--test" goto run_setup
if /I "%~1"=="--full" goto run_setup
echo === SAFETY PREFLIGHT: Android Kotlin unit tests ===
%PYTHON_CMD% scripts\stargrad_voice_setup.py --test
if errorlevel 1 (
  echo.
  echo BLOCKED: Android unit tests failed. Setup/build/install will not run.
  exit /b 1
)

:run_setup
echo === Stargrad Voice setup ===
%PYTHON_CMD% scripts\stargrad_voice_setup.py %*
set "RC=%ERRORLEVEL%"
goto done

:python_missing
echo Python 3 could not be installed automatically.
echo Install Python 3.13 and run this CMD again.
set "RC=9009"
goto done

:done
echo.
echo Stargrad Voice setup finished with exit code %RC%.
if "%~1"=="" pause
exit /b %RC%