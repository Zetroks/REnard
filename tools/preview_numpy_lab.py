"""Рендер окна numpy-модуля (нужен Pillow)."""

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
from user_logic.numpy_lab import NumpyLab  # noqa: E402


class FakeApp:
    def __init__(self) -> None:
        self.windows = []
        self.logs = []
        self.pending = 3
        self.coyote = object()

    def window(self, title: str = "Модуль", size=(360, 360)):
        window = ModuleWindow(None, title, size)
        self.windows.append(window)
        return window

    def every(self, interval_ms: int, callback):
        return 0

    def log(self, message: str) -> None:
        self.logs.append(message)

    def pending_frames(self, channel: str = "A") -> int:
        return self.pending

    def append_waveform(self, freqs, ints, channel: str = "A") -> bool:
        return True

    def clear_waveform(self, channel: str = "A") -> None:
        self.pending = 0


def main() -> int:
    (ROOT / "docs" / "images").mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    root.withdraw()
    apply_dark_theme(root)

    app = FakeApp()
    module = NumpyLab()
    module.init(app)
    module.built = 412
    module.last = module.build(3.2)
    module._refresh()

    window = app.windows[0]
    window.deiconify()
    window.attributes("-topmost", True)
    window.lift()
    window.update_idletasks()
    window.update()
    time.sleep(0.7)
    window.update()
    module._refresh()
    window.update()

    x, y = window.winfo_rootx(), window.winfo_rooty()
    w, h = window.winfo_width(), window.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(ROOT / "docs" / "images" / "numpy_lab_preview.png")
    window.destroy()
    root.destroy()
    print("saved numpy_lab_preview.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
