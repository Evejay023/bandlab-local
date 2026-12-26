@echo off
title BandLab Local — AI Brain (RTX 4050)
echo ====================================================
echo   BandLab Local - Cross-App AI Brain (Port 5177)
echo   RTX 4050 GPU-Trained PyTorch Neural Copilot
echo ====================================================
echo.
cd /d "c:\Dev\bandlab\ai_copilot"
if exist "E:\" (
  if not exist "E:\OllamaModels" mkdir "E:\OllamaModels"
  set "OLLAMA_MODELS=E:\OllamaModels"
)
where ollama >nul 2>nul && start "" /B ollama serve >nul 2>nul
"c:\Dev\bandlab\backend\.venv\Scripts\uvicorn.exe" main:app --host 127.0.0.1 --port 5177 --reload
pause
