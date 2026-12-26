@echo off
title BandLab Local - Media Downloader
echo Starting BandLab Local Media Downloader on port 5175...
start "BandLab Downloader" /D "c:\Dev\bandlab\downloader" cmd /k "c:\Dev\bandlab\backend\.venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 5175"
timeout /t 2 /nobreak >nul
start "" "http://localhost:5175"
