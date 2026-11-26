"""Рендер окна симулятора в PNG (нужен Pillow)."""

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

from engine import Engine, Waveform  # noqa: E402
from ui.main_window import apply_dark_theme  # noqa: E402
from ui.simulator_window import SimulatorWindow  # noqa: E402


def main() -> int:
    (ROOT / "docs" / "images").mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    root.withdraw()
    apply_dark_theme(root)

    engine = Engine()
    engine.enable_simulator(2)
    engine.set_coyote_strength("A", 42)
    engine.set_coyote_strength("B", 7)
    engine.coyote.play_ambient(Waveform.constant([20, 30, 40, 50], [60, 70, 80, 90]), "A")
    engine.coyote.play_ambient(Waveform.constant([100, 120, 140, 160], [30, 40, 50, 60]), "B")

    first = engine.get_pawprint("pawprint-1")
    first.button_pressed = True
    first.acceleration = 118
    first.angle_x = -40
    first.angle_y = 25
    second = engine.get_pawprint("pawprint-2")
    second.acceleration = 20

    window = SimulatorWindow(root, engine)
    window.deiconify()
    window.attributes("-topmost", True)
    window.lift()
    window.update_idletasks()
    window.update()
    time.sleep(0.8)
    window.update()

    x, y = window.winfo_rootx(), window.winfo_rooty()
    w, h = window.winfo_width(), window.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(ROOT / "docs" / "images" / "simulator_preview.png")
    window.destroy()
    engine.disable_simulator()
    engine.stop()
    root.destroy()
    print("saved simulator_preview.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
