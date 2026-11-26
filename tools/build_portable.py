"""Собирает портативную папку: исходники + venv + папки для волн и модулей.

Результат — `dist/estim-portable/`, запускается `run.bat` без установки Python.
Копируется ровно то, что нужно приложению: `engine/`, `ui/`, `_vendor/`,
`waves/`, `user_logic/`, `docs/`, `tools/`.

Запуск:  python tools/build_portable.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist" / "estim-portable"

COPY_DIRS = ["engine", "ui", "_vendor", "docs", "waves", "user_logic", "tools"]
COPY_FILES = ["main.py", "requirements.txt", "README.md"]

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".jedi_cache")

RUN_BAT = """@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
"%~dp0python\\Scripts\\python.exe" "%~dp0main.py" %*
if errorlevel 1 pause
"""

READ_ME = """Портативная версия DG-LAB Controller
=====================================

Запуск: двойной клик по run.bat. Python и библиотеки уже внутри (папка python).

Где что лежит:
  waves/         — волны в JSON; свои файлы кладите сюда
  user_logic/    — модули на Python; свои файлы кладите сюда
  docs/          — документация (протокол, API модулей, кадры numpy)
  device_state.json — появится рядом с run.bat после первого сохранения
                      (адреса устройств и soft limits)

Если папка лежит в Program Files или на диске без прав записи,
состояние уедет в %LOCALAPPDATA%\\dg-lab-controller\\device_state.json.

Папку можно копировать целиком на другой компьютер с Windows x64,
но там нужен установленный Python 3.13 (venv ссылается на него).
"""


def log(message: str) -> None:
    print(message, flush=True)


def copy_tree(source: Path, target: Path) -> None:
    if not source.exists():
        log(f"  пропуск (нет): {source.name}")
        return
    shutil.copytree(source, target, ignore=IGNORE, dirs_exist_ok=True)
    log(f"  + {source.name}")


def main() -> int:
    if DIST.exists():
        log(f"чищу {DIST}")
        shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir(parents=True, exist_ok=True)

    log("копирую файлы")
    for name in COPY_FILES:
        source = ROOT / name
        if source.exists():
            shutil.copy2(source, DIST / name)
            log(f"  + {name}")

    log("копирую папки")
    for name in COPY_DIRS:
        copy_tree(ROOT / name, DIST / name)

    log("копирую venv")
    copy_tree(ROOT / ".venv", DIST / "python")

    (DIST / "run.bat").write_text(RUN_BAT, encoding="utf-8", newline="\r\n")
    (DIST / "ЧИТАЙ.txt").write_text(READ_ME, encoding="utf-8")
    log("  + run.bat, ЧИТАЙ.txt")

    log("проверяю запуск")
    python = DIST / "python" / "Scripts" / "python.exe"
    if not python.exists():
        log("  ОШИБКА: нет python.exe в venv")
        return 1
    result = subprocess.run(
        [str(python), "-c", "import main; print('ok')"],
        cwd=str(DIST),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        log("  ОШИБКА импорта:")
        log(result.stdout[-2000:])
        log(result.stderr[-2000:])
        return 1

    size = sum(path.stat().st_size for path in DIST.rglob("*") if path.is_file())
    log(f"готово: {DIST}")
    log(f"размер: {size / (1024 * 1024):.1f} МБ")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
