@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."

echo === Installing PyInstaller ===
python -m pip install --upgrade --no-input pyinstaller pywin32-ctypes
if errorlevel 1 goto fail

echo === Building estim.exe (onedir, windowed, icon) ===
python -m PyInstaller --noconfirm --clean --onedir --windowed ^
  --name estim --paths _vendor ^
  --icon assets\icon.ico --add-data "assets;assets" ^
  --distpath dist --workpath build main.py
if errorlevel 1 goto fail

echo === Data next to the exe ===
if not exist "dist\estim" mkdir "dist\estim"
xcopy /E /I /Y waves       "dist\estim\waves"       >nul
xcopy /E /I /Y user_logic  "dist\estim\user_logic"  >nul
xcopy /E /I /Y docs        "dist\estim\docs"        >nul
copy /Y README.md "dist\estim\README.md" >nul
copy /Y LICENSE "dist\estim\LICENSE" >nul
copy /Y requirements.txt "dist\estim\requirements.txt" >nul

(
  echo Run: estim.exe from this folder.
  echo.
  echo waves\      - your JSON waveforms
  echo user_logic\ - your Python modules
  echo docs\       - documentation
  echo.
  echo Keep estim.exe next to the _internal folder, otherwise it fails with
  echo "Failed to load Python DLL".
) > "dist\estim\README.txt"

echo === Cleaning intermediate files ===
if exist build rmdir /S /Q build

echo.
echo Done: dist\estim\estim.exe
pause
exit /b 0

:fail
echo.
echo Build failed. Make sure Python 3.13 is installed and there is internet access.
pause
exit /b 1
