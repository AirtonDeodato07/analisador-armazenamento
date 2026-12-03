@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Abrindo o Analisador de Armazenamento... (feche esta janela para encerrar)
python analisador.py C:\
pause
