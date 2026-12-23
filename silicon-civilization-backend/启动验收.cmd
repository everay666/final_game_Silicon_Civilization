@echo off
setlocal
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Local Python environment not found. See backend\README.md.
    pause
    exit /b 1
)
rem Inherit caller environment; never set or print credentials here.
rem SILICON_LLM_CONFIG explicitly selects a profiles TOML. No default file is scanned.
rem Automatic paid submission stays OFF unless SILICON_LLM_AUTO_SUBMIT=1 is inherited.
rem Optional inherited limits: SILICON_LLM_AUTO_PROFILE, SILICON_LLM_AUTO_MAX_STEPS,
rem SILICON_LLM_AUTO_POLL_SECONDS, SILICON_LLM_AUTO_MAX_WALL_SECONDS,
rem SILICON_LLM_AUTO_CONCURRENCY, SILICON_LLM_AUTO_FALLBACK_STORM.
rem SILICON_DELIBERATION_MODE=pause (default) freezes simulation time while a resident
rem is thinking; set it to off to keep the old always-running behaviour.
echo Model settings are inherited from the caller environment; automatic submit defaults OFF.
echo Open http://127.0.0.1:8765/ after the server starts.
echo Press Ctrl+C to stop.
".venv\Scripts\python.exe" -B -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765 --workers 1
if errorlevel 1 pause
popd
