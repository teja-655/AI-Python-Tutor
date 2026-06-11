@echo off
echo ==============================================
echo       AI Python Tutor - Auto Setup Tool       
echo ==============================================
echo.

cd /d "%~dp0"

echo [1] Hard-killing any stuck servers from old folders...
taskkill /F /IM python.exe >nul 2>&1

echo.
if not exist venv (
    echo [2] Creating fresh virtual environment...
    python -m venv venv
) else (
    echo [2] Virtual environment already exists.
)

echo.
echo [3] Installing dependencies (this will be quick)...
call venv\Scripts\activate.bat
pip install -r requirements.txt

echo.
echo [4] Launching the server on 127.0.0.1...
echo Opening browser...
start http://127.0.0.1:5000/

echo.
echo Server is now running! DO NOT CLOSE THIS WINDOW.
python app.py

pause
