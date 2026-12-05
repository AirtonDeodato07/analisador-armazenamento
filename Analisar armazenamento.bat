@echo off
rem Analisa o disco onde o Windows esta instalado (C:, D: ou outro).
rem Para analisar outro disco ou pasta, arraste-o para cima deste arquivo
rem ou rode:  python analisador.py D:\
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python"
where python >nul 2>nul || set "PY=py"
where %PY% >nul 2>nul || (
  echo.
  echo  Python nao encontrado.
  echo  Instale em https://www.python.org/downloads/ e marque "Add python.exe to PATH".
  echo.
  pause
  exit /b 1
)
echo Abrindo o Analisador de Armazenamento... (feche esta janela para encerrar)
%PY% analisador.py %*
pause
