@echo off
rem Startet Qwen4-35B-A3B in Unsloth Studio mit optimierten Offload-Parametern.
rem Argumente werden durchgereicht, z. B.: start-qwen4.cmd -ContextSize 65536 -Benchmark
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0unsloth-qwen4.ps1" %*
if errorlevel 1 pause
