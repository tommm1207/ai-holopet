@echo off
setlocal
rem Paths are resolved from this script's own folder, so the project can live anywhere.
set "ROOT=%~dp0"
set "PLATFORMIO_CORE_DIR=%ROOT%tools\platformio\core"
set "PIO_EXE=%ROOT%tools\platformio\venv\Scripts\pio.exe"
if not exist "%PIO_EXE%" (
  echo [build_firmware] Bundled PlatformIO not found in "%ROOT%tools\platformio" - using "pio" from PATH.
  set "PIO_EXE=pio"
  set "PLATFORMIO_CORE_DIR="
)
cd /d "%ROOT%firmware"
if "%~1"=="" (
  "%PIO_EXE%" run
) else (
  "%PIO_EXE%" %*
)
