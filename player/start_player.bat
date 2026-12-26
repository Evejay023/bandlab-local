@echo off
title BandLab Local - Auto-Player Jukebox
echo Starting BandLab Local Auto-Player on port 5176...
start "BandLab Auto-Player" /D "c:\Dev\bandlab\player" cmd /k "c:\Dev\bandlab\backend\.venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 5176 --reload"
timeout /t 2 /nobreak >nul
start "" "http://localhost:5176"
