@echo off
setlocal
cd /d "%~dp0"
title PaperScope 2.0 - http://127.0.0.1:8011
set "DATA_DIR=data/dev_v2"
set "FRONTEND_DIST=frontend/dist-v2"
curl.exe --silent --fail --max-time 2 http://127.0.0.1:8011/api/v1/health >nul 2>&1
if not errorlevel 1 (
    start "" "http://127.0.0.1:8011"
    exit /b 0
)
if not exist "frontend\dist-v2\index.html" (
    pushd frontend
    call npm.cmd run build -- --outDir dist-v2
    if errorlevel 1 (popd & pause & exit /b 1)
    popd
)
echo PaperScope 2.0 starting at http://127.0.0.1:8011
echo Development data: data\dev_v2
echo Keep this window open. Press Ctrl+C to stop.
".venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8011
if errorlevel 1 pause
