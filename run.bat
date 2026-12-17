@echo off
rem Arvores do Parque do Flamengo - app do computador
cd /d "%~dp0"
if not exist .venv (
  echo Criando ambiente Python...
  python -m venv .venv || goto erro
)
call .venv\Scripts\activate.bat
python -m pip install -q -r requirements.txt || goto erro
start "" http://127.0.0.1:5050
python pc\app.py
goto fim
:erro
echo.
echo Falhou. Confira se o Python 3.10+ esta instalado.
pause
:fim
