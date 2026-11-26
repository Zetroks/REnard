@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."

echo === Установка PyInstaller ===
python -m pip install --upgrade --no-input pyinstaller pywin32-ctypes
if errorlevel 1 goto fail

echo === Сборка estim.exe (onedir) ===
python -m PyInstaller --noconfirm --clean --onedir --windowed ^
  --name estim --paths _vendor --distpath dist --workpath build main.py
if errorlevel 1 goto fail

echo === Данные рядом с exe ===
if not exist "dist\estim" mkdir "dist\estim"
xcopy /E /I /Y waves       "dist\estim\waves"       >nul
xcopy /E /I /Y user_logic  "dist\estim\user_logic"  >nul
xcopy /E /I /Y docs        "dist\estim\docs"        >nul
copy /Y README.md "dist\estim\README.md" >nul
copy /Y requirements.txt "dist\estim\requirements.txt" >nul

(
  echo Запускать: estim.exe из этой папки.
  echo.
  echo waves\      - свои волны в JSON
  echo user_logic\ - свои модули на Python
  echo docs\       - документация
  echo.
  echo Не переносите exe отдельно от папки _internal — без неё он не запустится.
) > "dist\estim\ЧИТАЙ.txt"

echo === Уборка промежуточных файлов ===
if exist build rmdir /S /Q build

echo.
echo Готово: dist\estim\estim.exe
echo Рядом лежат папки waves\ и user_logic\ — их можно править.
pause
exit /b 0

:fail
echo.
echo Сборка не удалась. Проверьте, что установлен Python 3.13 и есть интернет.
pause
exit /b 1
