@echo off
title BandLab Local - Music Production Workshop
echo Starting BandLab Local Music Production Workshop (Port 5174)...
start "BandLab Workshop" cmd /k "cd /d c:\Dev\bandlab\workshop && npm run dev"
timeout /t 3 /nobreak >nul
start http://localhost:5174
