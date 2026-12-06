@echo off
setlocal
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Local Python environment not found. See backend\README.md.
    pause
    exit /b 1
)
echo Open http://127.0.0.1:8765/ after the server starts.
echo Press Ctrl+C to stop.
".venv\Scripts\python.exe" -B -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765 --workers 1
if errorlevel 1 pause
popd
