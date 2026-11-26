"""Рендер панелей в PNG для визуальной проверки (нужен Pillow)."""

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

from engine import DeviceDescriptor, RawFrame  # noqa: E402
from ui.main_window import CoyotePanel, PawPrintPanel, apply_dark_theme  # noqa: E402


class FakeCoyote:
    connected = True
    battery = 87
    intensity_a = 42
    intensity_b = 7
    soft_limit_a = 200
    soft_limit_b = 150
    freq_balance_a = 120
    freq_balance_b = 80
    int_balance_a = 64
    int_balance_b = 32
    pulse_seq = 8
    last_pulse_a = ((10, 35), (14, 55), (20, 75), (28, 90))
    last_pulse_b = ((120, 20), (160, 40), (200, 30), (240, 15))
    descriptor = SimpleNamespace(address="C0:FF:EE:00:00:01")


class FakeEngine:
    def __init__(self) -> None:
        self.coyote = FakeCoyote()
        self.pawprints: dict[str, object] = {}

    def get_pawprint(self, key: str):
        return self.pawprints.get(key)

    def set_coyote_strength(self, channel, value) -> None: ...
    def set_coyote_soft_limit(self, channel, value) -> None: ...
    def set_coyote_balance(self, kind, channel, value) -> None: ...
    def start_coyote_pulse(self, channel, freqs, ints) -> None: ...
    def stop_coyote_pulse(self) -> None: ...
    def disable_coyote_output(self) -> None: ...


def main() -> int:
    (ROOT / "docs" / "images").mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    root.title("panel preview")
    apply_dark_theme(root)

    engine = FakeEngine()

    paw = SimpleNamespace(
        descriptor=DeviceDescriptor(
            kind="pawprint",
            address="18:25:21:07:46:C0",
            bluetooth_name="47L120300",
            key="pawprint-1",
        ),
        connected=True,
        raw_frame=RawFrame(
            color=0x05,
            sequence=42,
            button_pressed=True,
            acceleration=118,
            angle_x=-12,
            angle_y=7,
            angle_z=45,
            external_voltage=137,
        ),
        events=[],
        frame_count=1,
    )
    engine.pawprints["pawprint-1"] = paw

    coyote_panel = CoyotePanel(root, engine)
    coyote_panel.pack(fill="x", padx=10, pady=(10, 4))
    for step in range(10):
        coyote_panel.scope_a.push(
            ((10 + step * 12, 40 + step * 5), (30, 60), (60, 80), (100, 30))
        )
        coyote_panel.scope_b.push(
            ((240 - step * 12, 20), (200, 35), (150, 50), (100, 25))
        )
    coyote_panel.pulse_section.expand()
    for widget, value in zip(coyote_panel.pulse_freq, (10, 20, 30, 40)):
        widget.set(value)
    for widget, value in zip(coyote_panel.pulse_int, (10, 20, 30, 40)):
        widget.set(value)

    PawPrintPanel(root, engine, "pawprint-1").pack(fill="x", padx=6, pady=(2, 10))

    root.deiconify()
    root.attributes("-topmost", True)
    root.lift()
    root.focus_force()
    root.update_idletasks()
    root.update()
    time.sleep(0.6)
    root.update()

    x, y = root.winfo_rootx(), root.winfo_rooty()
    w, h = root.winfo_width(), root.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(ROOT / "docs" / "images" / "panel_preview.png")
    root.destroy()
    print("saved panel_preview.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
