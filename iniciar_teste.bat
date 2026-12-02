@echo off
rem Super App de Contratos - teste local com dados ficticios (Windows)
cd /d %~dp0
where python >nul 2>nul || goto semPython
if not exist .venv (
  echo Preparando o ambiente pela primeira vez. Leva alguns minutos...
  python -m venv .venv
)
fc /b requirements.txt .venv\requirements.instalado >nul 2>nul || (
  echo Instalando ou atualizando componentes...
  .venv\Scripts\python -m pip install --quiet -r requirements.txt && copy /y requirements.txt .venv\requirements.instalado >nul
)
set DJANGO_DEBUG=1
set DATABASE_URL=sqlite:///db_teste.sqlite3
.venv\Scripts\python manage.py migrar_com_backup
.venv\Scripts\python manage.py seed_demo
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000"
echo.
echo App no ar em http://127.0.0.1:8000  -  usuario: diretoria  senha: demo1234
echo Para parar, feche esta janela.
.venv\Scripts\python manage.py runserver
goto fim
:semPython
echo Python nao encontrado. Instale em https://www.python.org/downloads/
echo Na instalacao, marque "Add python.exe to PATH". Depois rode este arquivo de novo.
pause
:fim
