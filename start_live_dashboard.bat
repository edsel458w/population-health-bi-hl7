@echo off
cd /d "%~dp0"
echo Starting Diabetes BI Live Server (SuiteCRM MySQL -> Web Dashboard)...
echo Press Ctrl+C in this window to stop the server.
start "" "http://127.0.0.1:8050"
python server_bi_live.py
pause
