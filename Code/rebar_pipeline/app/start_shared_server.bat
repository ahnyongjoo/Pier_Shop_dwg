@echo off
rem Shared server: other PCs on the office network can open http://<this PC IP>:%REBAR_APP_PORT%
rem Keep this window open. Close it (or Ctrl+C) to stop the server.
cd /d "%~dp0"
set REBAR_APP_HOST=0.0.0.0
if "%REBAR_APP_PORT%"=="" set REBAR_APP_PORT=8765
python app_server.py
pause
