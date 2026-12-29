@echo off
title BandLab Local — Neon Bot AI (Free Cloud Providers)
echo ====================================================
echo   BandLab Local - Neon Bot AI Copilot (Port 5177)
echo   Multi-Provider Free Cloud AI + Cross-App Control
echo ====================================================
echo.
cd /d "c:\Dev\bandlab\ai_copilot"
"c:\Dev\bandlab\backend\.venv\Scripts\uvicorn.exe" main:app --host 127.0.0.1 --port 5177 --reload
pause
