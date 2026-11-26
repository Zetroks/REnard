"""Проверка панели Coyote и LCD-счётчиков без железа.

Создаёт скрытое окно Tk, подкладывает фальшивый Engine/Coyote.
Запуск:  python tools/smoke_coyote_ui.py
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

from ui.main_window import (  # noqa: E402
    CollapsibleSection,
    CoyotePanel,
    LcdSpinbox,
    frequency_color,
)


def _is_red(color: str) -> bool:
    return int(color[1:3], 16) > int(color[3:5], 16)


def _is_green(color: str) -> bool:
    return int(color[3:5], 16) > int(color[1:3], 16)

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


def wheel(delta: int) -> SimpleNamespace:
    return SimpleNamespace(delta=delta)


class FakeCoyote:
    def __init__(self) -> None:
        self.connected = True
        self.battery = 87
        self.intensity_a = 42
        self.intensity_b = 7
        self.soft_limit_a = 200
        self.soft_limit_b = 150
        self.freq_balance_a = 0
        self.freq_balance_b = 0
        self.int_balance_a = 0
        self.int_balance_b = 0
        self.pulse_seq = 0
        self.last_pulse_a: tuple = ()
        self.last_pulse_b: tuple = ()
        self.streaming = False
        self.descriptor = SimpleNamespace(address="C0:FF:EE:00:00:01")


class FakeEngine:
    def __init__(self, coyote=None) -> None:
        self.coyote = coyote
        self.calls: list[tuple] = []

    def set_coyote_strength(self, channel, value):
        self.calls.append(("strength", channel, value))

    def set_coyote_soft_limit(self, channel, value):
        self.calls.append(("soft", channel, value))

    def set_coyote_balance(self, kind, channel, value):
        self.calls.append(("balance", kind, channel, value))

    def start_coyote_pulse(self, channel, freqs, ints):
        self.calls.append(("pulse", channel, list(freqs), list(ints)))

    def stop_coyote_pulse(self):
        self.calls.append(("stop_pulses",))

    def disable_coyote_output(self):
        self.calls.append(("stop",))


def main() -> int:
    root = tk.Tk()
    root.withdraw()
    try:
        print("1) LCD-счётчик")
        lcd = LcdSpinbox(ttk.Frame(root), value=5, minimum=0, maximum=200, digits=3)
        check("формат 005", lcd.display.cget("text") == "005", lcd.display.cget("text"))
        lcd._nudge(1)
        check("+1 -> 006", lcd.get() == 6)
        lcd._on_wheel(wheel(120))
        check("колесо +1 -> 007", lcd.get() == 7)
        lcd._on_wheel(wheel(-240))
        check("колесо -2 -> 005", lcd.get() == 5)
        lcd.set(999)
        check("зажим по максимуму 200", lcd.get() == 200, str(lcd.get()))
        lcd.set(-5)
        check("зажим по минимуму 0", lcd.get() == 0, str(lcd.get()))
        calls: list[int] = []
        lcd.command = calls.append
        lcd._nudge(3)
        check("команда вызвана со значением", calls == [3], str(calls))

        print("2) Раскрывающаяся секция")
        section = CollapsibleSection(ttk.Frame(root), "test", expanded=False)
        check("по умолчанию свёрнута", section.body.winfo_manager() == "")
        section.toggle()
        root.update_idletasks()
        check("раскрывается", section.body.winfo_manager() == "pack", section.body.winfo_manager())
        section.toggle()
        root.update_idletasks()
        check("сворачивается", section.body.winfo_manager() == "")

        print("3) Панель без Coyote")
        engine = FakeEngine(coyote=None)
        panel = CoyotePanel(ttk.Frame(root), engine)
        check("статус «не подключён»", panel.status_var.get() == "не подключён", panel.status_var.get())
        check("интенсивность A = 000", panel.strength_a.display.cget("text") == "000")
        check("battery прочерк", "—" in panel.battery_var.get(), panel.battery_var.get())

        print("4) Панель с подключённым Coyote")
        engine.coyote = FakeCoyote()
        panel.refresh()
        check("A = 042", panel.strength_a.display.cget("text") == "042", panel.strength_a.display.cget("text"))
        check("B = 007", panel.strength_b.display.cget("text") == "007", panel.strength_b.display.cget("text"))
        check("батарея 87", "87" in panel.battery_var.get(), panel.battery_var.get())
        check("soft limit B = 150", panel.soft_b_var.get() == 150, str(panel.soft_b_var.get()))

        print("5) Кнопки и колесо шлют в Engine")
        engine.calls.clear()
        panel.strength_a.plus_button.invoke()
        check("+ на A -> strength 43", engine.calls == [("strength", "A", 43)], str(engine.calls))
        engine.calls.clear()
        panel.strength_b._on_wheel(wheel(-120))
        check("колесо на B -> strength 6", engine.calls == [("strength", "B", 6)], str(engine.calls))

        print("6) Лимиты и балансы")
        engine.calls.clear()
        panel.soft_a_var.set(120)
        panel._apply_limit("soft_limit", "A", panel.soft_a_var)
        panel.freq_b_var.set(77)
        panel._apply_limit("freq", "B", panel.freq_b_var)
        panel.int_a_var.set(33)
        panel._apply_limit("int", "A", panel.int_a_var)
        check(
            "вызовы лимитов/балансов",
            engine.calls
            == [("soft", "A", 120), ("balance", "freq", "B", 77), ("balance", "int", "A", 33)],
            str(engine.calls),
        )

        print("7) Pulse test: Send и Stop")
        engine.calls.clear()
        panel.pulse_section.expand()
        for widget in panel.pulse_freq:
            widget.set(96)
        for widget in panel.pulse_int:
            widget.set(50)
        panel.send_button.invoke()
        check(
            "Send -> 4 пары",
            engine.calls == [("pulse", "A", [96] * 4, [50] * 4)],
            str(engine.calls),
        )
        engine.calls.clear()
        panel.pulse_channel.set("B")
        panel.send_button.invoke()
        check("канал B", engine.calls and engine.calls[0][1] == "B", str(engine.calls))
        engine.calls.clear()
        panel.stop_pulses_button.invoke()
        check("Stop pulses", engine.calls == [("stop_pulses",)], str(engine.calls))

        print("8) STOP")
        engine.calls.clear()
        panel.stop_button.invoke()
        check("STOP -> disable_output", engine.calls == [("stop",)], str(engine.calls))

        print("9) Осциллограммы выхода")
        check("10 — красный", _is_red(frequency_color(10)), frequency_color(10))
        check("240 — зелёный", _is_green(frequency_color(240)), frequency_color(240))
        engine.coyote.pulse_seq = 1
        engine.coyote.last_pulse_a = ((10, 50), (20, 80), (30, 100), (100, 20))
        engine.coyote.last_pulse_b = ((240, 0), (10, 0), (10, 0), (10, 0))
        panel.refresh()
        check("дорожка A: 4 столбика", len(panel.scope_a.find_all()) == 4, str(len(panel.scope_a.find_all())))
        check("дорожка B: тишина не рисуется", len(panel.scope_b.find_all()) == 0)
        panel.refresh()
        check("без нового кадра не растёт", len(panel.scope_a.find_all()) == 4, str(len(panel.scope_a.find_all())))
        engine.coyote.connected = False
        panel.refresh()
        check("при отключении дорожки чистятся", len(panel.scope_a.find_all()) == 0)

        print("10) Дорожки бегут без событий (свой тик опроса)")
        engine.coyote.connected = True
        engine.coyote.pulse_seq = 5
        engine.coyote.last_pulse_a = ((10, 40), (20, 60), (30, 80), (40, 100))
        engine.coyote.last_pulse_b = ((10, 10), (10, 10), (10, 10), (10, 10))
        panel.refresh_scopes()
        check("добавились 4 столбика", len(panel.scope_a.find_all()) == 4, str(len(panel.scope_a.find_all())))
        panel.refresh_scopes()
        check("без нового кадра не растёт", len(panel.scope_a.find_all()) == 4)
        engine.coyote.pulse_seq = 6
        panel.refresh_scopes()
        check("новый кадр добавляет ещё 4", len(panel.scope_a.find_all()) == 8, str(len(panel.scope_a.find_all())))

        print("11) Подсказка про нулевой уровень")
        engine.coyote.streaming = True
        engine.coyote.intensity_a = 0
        engine.coyote.intensity_b = 0
        engine.coyote.pulse_seq = 7
        panel.refresh_scopes()
        check("видно «уровень 0»", "уровень 0" in panel.status_var.get(), panel.status_var.get())
        engine.coyote.intensity_a = 30
        engine.coyote.pulse_seq = 8
        panel.refresh_scopes()
        check("исчезает при уровне > 0", "уровень 0" not in panel.status_var.get(), panel.status_var.get())
        print("12) Pulse test: частота 1…255 и подсветка вне спецификации")
        freq = panel.pulse_freq[0]
        check("минимум 1", freq.minimum == 1, str(freq.minimum))
        check("максимум 255", freq.maximum == 255, str(freq.maximum))
        freq.set(5, notify=True)
        check("5 подсвечено красным", str(freq.display.cget("fg")) == "#ff5555", str(freq.display.cget("fg")))
        freq.set(50, notify=True)
        check("50 обычным цветом", str(freq.display.cget("fg")) != "#ff5555")
        freq.set(241, notify=True)
        check("241 тоже вне спецификации", str(freq.display.cget("fg")) == "#ff5555")

        engine.calls.clear()
        panel.pulse_channel.set("A")
        for widget in panel.pulse_freq:
            widget.set(5)
        for widget in panel.pulse_int:
            widget.set(50)
        panel.send_button.invoke()
        check(
            "Send отправляет 5 как есть",
            engine.calls == [("pulse", "A", [5] * 4, [50] * 4)],
            str(engine.calls),
        )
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
