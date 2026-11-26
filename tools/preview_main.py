"""Рендер главного окна с панелью лога (нужен Pillow)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

import tkinter as tk  # noqa: E402

from PIL import ImageGrab  # noqa: E402

from engine import Engine, logbus  # noqa: E402
from ui.main_window import DGMainWindow, apply_dark_theme  # noqa: E402


def main() -> int:
    (ROOT / "docs" / "images").mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    root.withdraw()
    apply_dark_theme(root)

    engine = Engine()
    engine.enable_simulator(2)
    engine.set_coyote_strength("A", 42)
    window = DGMainWindow(engine)
    window.geometry("980x760")

    for line in (
        "engine started",
        "simulator: включён (Coyote + 2 PawPrint)",
        "coyote: battery 100",
        "module: загружен user_logic/numpy_lab.py",
        "numpy_lab готов",
        "pawprint-1: кадр 0x50, кнопка нажата",
        "module: тик 20 Гц, очередь 3 кадра",
    ):
        logbus.push(line + "\n")

    window.deiconify()
    window.attributes("-topmost", True)
    window.lift()
    window.update_idletasks()
    window.update()
    window._refresh_log()
    time.sleep(0.8)
    window.update()

    x, y = window.winfo_rootx(), window.winfo_rooty()
    w, h = window.winfo_width(), window.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(ROOT / "docs" / "images" / "main_log_preview.png")
    window.destroy()
    engine.disable_simulator()
    engine.stop()
    root.destroy()
    print("saved main_log_preview.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
