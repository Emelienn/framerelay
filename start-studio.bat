@echo off
setlocal
set "PYTHONPATH=%~dp0src;%PYTHONPATH%"
set "WORKSPACE=%~1"
if "%WORKSPACE%"=="" set "WORKSPACE=%CD%"
python -m framerelay doctor
if errorlevel 1 (
  echo Install Python 3.10+ and FFmpeg first.
  pause
  exit /b 1
)
echo Open http://127.0.0.1:8765 on this computer.
python -m framerelay serve --workspace "%WORKSPACE%"
endlocal
