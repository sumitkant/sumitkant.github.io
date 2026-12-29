@echo off
cd /d "%~dp0"
python -m pip install -q websocket-client
python tv_india_fetch.py
echo.
echo Done. monthly.csv, daily.csv and symbols.json are in this folder.
pause
