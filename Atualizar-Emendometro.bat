@echo off
chcp 65001 >nul
title Atualizar Emendometro
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0atualizar.ps1"
