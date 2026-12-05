@echo off
rem Logon-Wrapper: laedt das Modell still im Hintergrund (ohne Fenster).
powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0unsloth-qwen4.ps1" -StartApp >> "%~dp0qwen4-logon.log" 2>&1
