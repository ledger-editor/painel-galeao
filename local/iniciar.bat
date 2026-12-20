@echo off
chcp 65001 >nul
cd /d %~dp0
echo Iniciando o Painel Galeao... o navegador vai abrir sozinho.
echo Para parar, feche esta janela.
python painel.py
pause
