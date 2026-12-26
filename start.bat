@echo off
title BandLab Local - Full Studio Suite

echo Starting BandLab Local Backend on port 8000...
start "BandLab Backend" /D "c:\Dev\bandlab\backend" cmd /k ".venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 8000"

timeout /t 2 /nobreak >nul

echo Starting Practice Studio on port 5173...
start "BandLab Practice Studio" /D "c:\Dev\bandlab\frontend" cmd /k "npm run dev"

echo Starting Production Workshop on port 5174...
start "BandLab Production Workshop" /D "c:\Dev\bandlab\workshop" cmd /k "npm run dev"

echo Starting Media Downloader on port 5175...
start "BandLab Media Downloader" /D "c:\Dev\bandlab\downloader" cmd /k "c:\Dev\bandlab\backend\.venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 5175"

echo Starting Auto-Player Jukebox on port 5176...
start "BandLab Auto-Player" /D "c:\Dev\bandlab\player" cmd /k "c:\Dev\bandlab\backend\.venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 5176 --reload"

echo Starting BandLab AI Brain (RTX 4050) on port 5177...
start "BandLab AI Brain" /D "c:\Dev\bandlab\ai_copilot" cmd /k "c:\Dev\bandlab\backend\.venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 5177 --reload"

timeout /t 4 /nobreak >nul
start "" "http://localhost:5173"
start "" "http://localhost:5176"
