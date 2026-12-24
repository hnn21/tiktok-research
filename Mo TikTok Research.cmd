@echo off
chcp 65001 >nul
title TikTok Research
cd /d "%~dp0"
uv run ttr web
if errorlevel 1 pause
