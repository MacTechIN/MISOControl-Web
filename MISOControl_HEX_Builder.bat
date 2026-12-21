@echo off
chcp 65001 >nul
cd /d "%~dp0"
pythonw "%~dp0tools\miso_hex_builder.py"
if errorlevel 1 (
    python "%~dp0tools\miso_hex_builder.py"
    pause
)
