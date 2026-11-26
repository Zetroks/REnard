"""Корень программы: исходники, портативная папка или собранный exe.

Из исходников корень — папка с `main.py` (родитель `engine/`).
У собранного PyInstaller-приложения — папка с exe (onedir/onefile).
"""

from __future__ import annotations

import sys
from pathlib import Path


def project_root() -> Path:
    if getattr(sys, "frozen", False):  # PyInstaller: exe рядом с папками данных
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ROOT = project_root()


def resource_path(relative: str) -> Path:
    """Путь к ресурсу (иконка и т.п.): в exe — из распакованного бандла PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", ROOT))
    return base / relative
