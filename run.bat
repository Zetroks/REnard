@echo off
rem ---------------------------------------------------------------------------
rem  Запуск DG-LAB Custom Controller в виртуальном окружении .venv
rem
rem  Первый запуск: создаёт .venv и ставит зависимости из requirements.txt.
rem  Установка идёт с --no-cache-dir (иначе pip на Windows умеет зависать на
rem  ответе 304 от PyPI), с таймаутами и логом в .venv\pip-install.log.
rem  Если зависимости поставить не удалось — запускает системным Python.
rem ---------------------------------------------------------------------------
chcp 65001 >nul
cd /d "%~dp0"

set "VENV=%~dp0.venv"
set "VPY=%VENV%\Scripts\python.exe"
set "PIPLOG=%VENV%\pip-install.log"
set "APP=main.py"

where python >nul 2>&1
if errorlevel 1 goto no_python

rem --- 1. Виртуальное окружение ----------------------------------------------
if not exist "%VPY%" goto create_venv

rem Окружение есть, но pip в нём мог не установиться — тогда пересоздаём.
"%VPY%" -m pip --version >nul 2>&1
if not errorlevel 1 goto check_deps
echo Окружение .venv повреждено, пересоздаю...
rmdir /s /q "%VENV%"

:create_venv
if exist "%VPY%" goto check_deps
echo [1/2] Создаю виртуальное окружение .venv ...
python -m venv "%VENV%"
if not exist "%VPY%" goto system_python

rem --- 2. Зависимости --------------------------------------------------------
:check_deps
"%VPY%" -c "import sys;sys.path.append('_vendor');import bleak,dg_lab_devices" >nul 2>&1
if not errorlevel 1 goto run

echo [2/2] Устанавливаю зависимости из requirements.txt ...
echo       лог: %PIPLOG%
set "PIPARGS=-m pip install --no-input --no-cache-dir --timeout 15 --retries 1 --progress-bar off --disable-pip-version-check -r requirements.txt"
rem Установка под сторожем: если pip зависнет, он будет снят через 3 минуты.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=Start-Process -FilePath $env:VPY -ArgumentList $env:PIPARGS -PassThru -NoNewWindow -RedirectStandardOutput $env:PIPLOG -RedirectStandardError ($env:PIPLOG+'.err'); if(-not $p.WaitForExit(180000)){ $p.Kill(); exit 2 }; exit $p.ExitCode"
if errorlevel 1 goto pip_failed

"%VPY%" -c "import sys;sys.path.append('_vendor');import bleak,dg_lab_devices" >nul 2>&1
if errorlevel 1 goto pip_failed
goto run

:pip_failed
echo.
echo Не удалось установить зависимости (или установка зависла и была прервана).
if not exist "%PIPLOG%" goto system_python
echo --- последние строки лога ---
powershell -NoProfile -Command "Get-Content -Tail 12 -Encoding UTF8 $env:PIPLOG" 2>nul
echo ----------------------------
goto system_python

rem --- 3. Запуск -------------------------------------------------------------
:run
"%VPY%" "%APP%" %*
if errorlevel 1 goto failed
exit /b 0

rem --- Фолбэк: системный Python (SDK подхватится из _vendor, если он есть) ---
:system_python
echo.
echo Запускаю системным Python.
python "%APP%" %*
if errorlevel 1 goto failed
exit /b 0

:no_python
echo.
echo Python не найден в PATH. Установите Python 3.10+ и включите
echo "Add Python to PATH" в установщике, затем запустите run.bat снова.
pause
exit /b 1

:failed
echo.
echo Приложение завершилось с ошибкой.
pause
exit /b 1
