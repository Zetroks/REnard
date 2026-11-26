"""Рендер окна модуля в PNG (нужен Pillow)."""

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

from ui.main_window import apply_dark_theme  # noqa: E402
from ui.module_ui import ModuleWindow  # noqa: E402


class FakePaw:
    def __init__(self, color: int) -> None:
        self.connected = True
        self.led_color = color


class FakeEngine:
    def __init__(self) -> None:
        self.pawprints = {"pawprint-1": FakePaw(1), "pawprint-2": FakePaw(2)}
        self.coyote = None

    def get_pawprint(self, key):
        return self.pawprints.get(key)


def main() -> int:
    (ROOT / "docs" / "images").mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    root.withdraw()
    apply_dark_theme(root)

    window = ModuleWindow(FakeEngine(), "UI demo", (460, 520))
    controls = window.group("Управление")
    controls.field("Сила", value=42, minimum=0, maximum=100)
    controls.slider("Плавно", value=35, minimum=0, maximum=100)
    controls.button("Мигнуть")
    pad = window.touchpad("Проведи по площадке")
    window.paw_selector("Устройство")
    window.bar("Уровень", value=42, maximum=100)
    window.label("x=0.42  y=0.61  ->  42")
    pad.last_point = (0.42, 0.61)

    window.deiconify()
    window.attributes("-topmost", True)
    window.lift()
    window.update_idletasks()
    window.update()
    pad._redraw()
    time.sleep(0.6)
    window.update()

    x, y = window.winfo_rootx(), window.winfo_rooty()
    w, h = window.winfo_width(), window.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(ROOT / "docs" / "images" / "module_ui_preview.png")
    window.destroy()
    root.destroy()
    print("saved module_ui_preview.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
