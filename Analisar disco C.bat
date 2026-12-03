@echo off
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
%PY% analisador.py C:\
pause
