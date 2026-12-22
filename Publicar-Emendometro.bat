@echo off
chcp 65001 >nul
title Publicar Emendometro
cd /d "%~dp0"
echo.
echo  Publicando a pasta site\ no Cloudflare Pages (emendometro.pages.dev)...
echo  Se pedir login, aprove na aba do Cloudflare que abrir no navegador.
echo.
call npx -y wrangler whoami >nul 2>&1 || call npx -y wrangler login
call npx -y wrangler pages deploy site --project-name emendometro --branch main --commit-dirty=true
echo.
echo  Se apareceu "Deployment complete", esta no ar: https://emendometro.pages.dev
pause
