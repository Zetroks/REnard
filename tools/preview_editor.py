"""Рендер окна редактора в PNG для визуальной проверки (нужен Pillow)."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

import tkinter as tk  # noqa: E402
from tkinter import ttk  # noqa: E402

from PIL import ImageGrab  # noqa: E402

from ui.editor_window import CodeEditor  # noqa: E402
from ui.main_window import apply_dark_theme  # noqa: E402


def main() -> int:
    (ROOT / "docs" / "images").mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    root.withdraw()
    apply_dark_theme(root)

    engine = SimpleNamespace(started=False, user_module_path=None)
    editor = CodeEditor(root, engine, ROOT / "user_logic" / "button_blink.py")
    editor.geometry("900x560")
    editor.deiconify()
    editor.attributes("-topmost", True)
    editor.lift()
    editor.focus_force()
    editor.text.mark_set("insert", "2.0")
    editor.update_idletasks()
    editor.update()
    time.sleep(0.8)
    editor.update()

    x, y = editor.winfo_rootx(), editor.winfo_rooty()
    w, h = editor.winfo_width(), editor.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(ROOT / "docs" / "images" / "editor_preview.png")
    editor.destroy()
    root.destroy()
    print("saved editor_preview.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
