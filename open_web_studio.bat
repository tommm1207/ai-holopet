@echo off
title AI HoloPet Web Studio Launcher
set "ROOT_DIR=%~dp0"
powershell -NoProfile -Command "try { Invoke-RestMethod -Uri 'http://127.0.0.1:8765/health' -TimeoutSec 1 | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
    rem python app.py listens on 127.0.0.1 only, unless a real AGENT_API_TOKEN is set in agent-server\.env
    start "AI HoloPet Agent Server" /min cmd /c "cd /d ""%ROOT_DIR%agent-server"" && .\.venv\Scripts\python.exe app.py"
    timeout /t 2 /nobreak >nul
)
start "" "http://127.0.0.1:8765"
