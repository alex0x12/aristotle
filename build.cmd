@echo off
rem The same targets as the Makefile, for Windows without make. Help: build.cmd help
rem The execution policy forbids scripts by default, so build.ps1 runs with
rem Bypass for this launch only.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" %*
exit /b %ERRORLEVEL%
