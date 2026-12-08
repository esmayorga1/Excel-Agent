@echo off
chcp 65001 >nul
setlocal

:: Raiz portable del proyecto (carpeta donde vive este .bat)
set "ROOT=%~dp0"
set "VENV_PYTHON=%ROOT%.venv\Scripts\python.exe"
set "PYTHONPATH=%ROOT%src"

echo ============================================================
echo   Excel Agent (LangGraph + FastAPI + React)
echo ============================================================
echo.

if not exist "%VENV_PYTHON%" (
    echo [ERROR] No se encontro el entorno virtual en:
    echo         %VENV_PYTHON%
    echo Crea el entorno con: python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

if not exist "%ROOT%frontend\node_modules" (
    echo [INFO] Instalando dependencias del frontend por primera vez...
    call npm install --prefix "%ROOT%frontend"
    if errorlevel 1 (
        echo [ERROR] Fallo la instalacion de dependencias de Node.
        pause
        exit /b 1
    )
)

if not exist "%ROOT%.env" (
    echo [AVISO] Aun no existe el archivo .env con tu OPENROUTER_API_KEY.
    echo         Copia .env.example a .env para habilitar el chat con OpenRouter.
    echo.
)

echo [1/3] Iniciando Backend FastAPI en http://127.0.0.1:8000 ...
start "Excel Agent - Backend FastAPI" /D "%ROOT%" cmd /k ".venv\Scripts\python.exe -m excel_agent.api.server"

echo [2/3] Iniciando Frontend React (Vite) en http://localhost:5173 ...
start "Excel Agent - Frontend React" /D "%ROOT%frontend" cmd /k "npm run dev"

echo [3/3] Esperando arranque y abriendo el navegador...
timeout /t 4 /nobreak >nul
start "" "http://localhost:5173"

echo.
echo Servicios iniciados correctamente:
echo   - Interfaz Web : http://localhost:5173
echo   - API Swagger  : http://127.0.0.1:8000/docs
echo.
echo Para detener la aplicacion, cierra las dos ventanas abiertas (Backend y Frontend).
endlocal
