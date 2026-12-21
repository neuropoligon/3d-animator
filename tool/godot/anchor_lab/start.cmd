@echo off
setlocal
set "GODOT=D:\Godot_v4.7.2-stable_win64.exe\Godot_v4.7.2-stable_win64_console.exe"
set "QUEUE=D:\My projects\game-project-godot\tools\run_queued.ps1"
if not exist "%GODOT%" set "GODOT=godot"
if exist "%QUEUE%" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%QUEUE%" -Lane godot -Exe "%GODOT%" --path "%~dp0."
) else (
  "%GODOT%" --path "%~dp0."
)
