@echo off
rem Tako for Windows (preview). Double click this file: the panel opens in your browser.
rem Closing this window ends Tako. State lives in %LOCALAPPDATA%\Tako.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tako.ps1" %*
if errorlevel 1 pause
