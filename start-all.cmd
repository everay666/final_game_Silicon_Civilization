@echo off
rem One-click start: backend (8765) then frontend (5173).
rem No interactive key prompt: enter the API key on the web "model settings" page.
rem Automatic paid submission is ON by default once a key is configured.
rem Usage: start-all.cmd [-NoAutoSubmit] [-BaseUrl URL] [-Model NAME]
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-all.ps1" %*
