@echo off
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
    python -m venv venv
    if errorlevel 1 goto error
)
call venv\Scripts\activate.bat
if errorlevel 1 goto error
python -m pip install -r requirements.txt
if errorlevel 1 goto error
python CONFIGURAR.py
if errorlevel 1 goto error
python app.py
if errorlevel 1 goto error
exit /b 0
:error
echo Error al preparar o iniciar el proyecto. Comprueba que Python este instalado.
pause
exit /b 1
