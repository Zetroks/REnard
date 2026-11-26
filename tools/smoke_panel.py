"""Проверка компактной панели PawPrint: отрисовка и форматирование без железа.

Создаёт скрытое окно Tk, подкладывает фальшивое устройство и сверяет тексты.
Запуск:  python tools/smoke_panel.py
"""

from __future__ import annotations

import sys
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

from engine import DeviceDescriptor, RawFrame  # noqa: E402
from ui.main_window import (  # noqa: E402
    BUTTON_IDLE_COLOR,
    BUTTON_PRESSED_COLOR,
    PAWPRINT_COLORS,
    PAWPRINT_OFF_COLOR,
    PawPrintPanel,
)

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


class FakeEngine:
    def __init__(self) -> None:
        self.pawprints: dict[str, object] = {}

    def get_pawprint(self, key: str):
        return self.pawprints.get(key)


def texts(panel: PawPrintPanel) -> tuple[str, str, list[str]]:
    return (
        panel.accel_label.cget("text"),
        panel.voltage_label.cget("text"),
        [label.cget("text") for label in panel.angle_labels],
    )


class FakePaw:
    """Подставное устройство: хранит кадр и запоминает команды свету."""

    def __init__(self, **kwargs) -> None:
        self.descriptor = DeviceDescriptor(
            kind="pawprint",
            address="AA:BB:CC:DD:EE:FF",
            bluetooth_name="47L120300",
            key="pawprint-1",
        )
        self.connected = True
        self.raw_frame = None
        self.events: list = []
        self.frame_count = 0
        self.led_calls: list[tuple] = []
        for name, value in kwargs.items():
            setattr(self, name, value)

    def set_led(self, color: int) -> None:
        self.led_calls.append(("led", color))

    def set_led_blink(self, color1: int, color2: int, speed: int) -> None:
        self.led_calls.append(("blink", color1, color2, speed))


def make_device(**kwargs) -> FakePaw:
    return FakePaw(**kwargs)


def main() -> int:
    root = tk.Tk()
    root.withdraw()
    try:
        engine = FakeEngine()
        device = make_device()
        engine.pawprints["pawprint-1"] = device
        panel = PawPrintPanel(ttk.Frame(root), engine, "pawprint-1")

        print("1) Панель компактная")
        check("нет заголовка с именем", not hasattr(panel, "label"))
        check("нет строки статуса", not hasattr(panel, "connected_var"))
        check("нет списка событий", not hasattr(panel, "events_list"))

        print("2) Нет данных")
        accel, voltage, angles = texts(panel)
        check("accel — прочерк", accel == "↑    —", repr(accel))
        check("voltage — прочерк", voltage == "⚡    — V", repr(voltage))
        check("angles — прочерки", angles == ["X    —", "Y    —", "Z    —"], str(angles))
        check(
            "индикатор погашен",
            str(panel.color_canvas.itemcget(panel._swatch, "fill")) == PAWPRINT_OFF_COLOR,
        )
        check("кнопка не нажата", str(panel.button_label.cget("foreground")) == BUTTON_IDLE_COLOR)

        print("3) Кадр с данными")
        device.raw_frame = RawFrame(
            color=0x04,
            sequence=7,
            button_pressed=True,
            acceleration=123,
            angle_x=-5,
            angle_y=12,
            angle_z=127,
            external_voltage=42,
        )
        device.frame_count = 1
        panel.refresh()
        accel, voltage, angles = texts(panel)
        check("accel=123", accel == "↑  123", repr(accel))
        check("voltage=0.42 V", voltage == "⚡ 0.42 V", repr(voltage))
        check("angles -5/+12/+127", angles == ["X   -5", "Y  +12", "Z +127"], str(angles))
        check(
            "цвет индикатора = синий",
            str(panel.color_canvas.itemcget(panel._swatch, "fill")) == PAWPRINT_COLORS[0x04],
        )
        check("кнопка нажата", str(panel.button_label.cget("foreground")) == BUTTON_PRESSED_COLOR)

        print("4) Ширина строки не меняется")
        widths = set()
        for acc in (0, 9, 123, 255):
            device.raw_frame = RawFrame(acceleration=acc, external_voltage=acc % 211)
            panel.refresh()
            widths.add((len(panel.accel_label.cget("text")), len(panel.voltage_label.cget("text"))))
        check("ширина accel/voltage постоянна", len(widths) == 1, str(widths))

        print("5) Кнопка отпущена и неизвестный цвет")
        device.raw_frame = RawFrame(color=0x09, button_pressed=False)
        panel.refresh()
        check("кнопка отпущена", str(panel.button_label.cget("foreground")) == BUTTON_IDLE_COLOR)
        check(
            "неизвестный цвет -> выключен",
            str(panel.color_canvas.itemcget(panel._swatch, "fill")) == PAWPRINT_OFF_COLOR,
        )

        print("6) Плечевые огни")
        device.led_calls.clear()
        panel.led_button.set(0x02, notify=True)
        check("цвет 1 -> постоянный", device.led_calls == [("led", 2)], str(device.led_calls))
        device.led_calls.clear()
        panel.led_button2.set(0x04, notify=True)
        check("цвет 2 -> мигание", device.led_calls == [("blink", 2, 4, 1)], str(device.led_calls))
        device.led_calls.clear()
        panel._toggle_speed()
        check("fast -> speed 2", device.led_calls == [("blink", 2, 4, 2)], str(device.led_calls))
        check("подпись fast", panel.speed_button.cget("text") == "fast")
        device.led_calls.clear()
        panel.led_button2.set(0x00, notify=True)
        check("цвет 2 выкл -> постоянный", device.led_calls == [("led", 2)], str(device.led_calls))
        device.led_calls.clear()
        panel.led_button.set(0x00, notify=True)
        check("цвет 1 выкл -> гасим", device.led_calls == [("led", 0)], str(device.led_calls))

        print("7) Устройство отключилось / пропало")
        device.connected = False
        panel.refresh()
        accel, voltage, angles = texts(panel)
        check(
            "отключено -> прочерки",
            (accel, voltage) == ("↑    —", "⚡    — V"),
            f"{accel!r} {voltage!r}",
        )
        engine.pawprints.clear()
        panel.refresh()
        accel, voltage, angles = texts(panel)
        check("панель сброшена", (accel, voltage) == ("↑    —", "⚡    — V"), f"{accel!r} {voltage!r}")
    finally:
        root.destroy()

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
