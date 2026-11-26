"""Проверка модульного слоя и тестовой сессии button_blink.

Запуск:  python tools/smoke_module.py
"""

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

from engine import Engine, LedColor, Module, ModuleHost, RawFrame  # noqa: E402

FAILURES: list[str] = []
MODULE = ROOT / "user_logic" / "button_blink.py"


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


class FakePaw:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def set_led(self, color) -> None:
        self.calls.append(("led", int(color)))

    def set_led_blink(self, color1, color2, speed) -> None:
        self.calls.append(("blink", int(color1), int(color2), speed))


class FakeEngine:
    def __init__(self) -> None:
        self.pawprints: dict[str, FakePaw] = {"pawprint-1": FakePaw()}
        self.logs: list[str] = []

    def get_pawprint(self, key: str):
        return self.pawprints.get(key)

    def log(self, message: str) -> None:
        self.logs.append(message)


def press(host: ModuleHost, pressed: bool) -> None:
    host.dispatch(("frame", "pawprint-1", RawFrame(button_pressed=pressed)))


def main() -> int:
    print("1) Загрузка модуля")
    engine = FakeEngine()
    paw = engine.pawprints["pawprint-1"]
    host = ModuleHost(engine, str(MODULE))
    host.start()
    check("модуль загружен", host.module is not None)
    check("это ButtonBlink", type(host.module).__name__ == "ButtonBlink", type(host.module).__name__)
    check("init залогирован", any("button_blink готов" in line for line in engine.logs), str(engine.logs[-1:]))

    print("2) Нажатие включает мигание цветом 1")
    press(host, True)
    check("blink(yellow, off, slow)", paw.calls == [("blink", 1, 0, 1)], str(paw.calls))

    print("3) Повторные кадры не дёргают модуль")
    paw.calls.clear()
    press(host, True)
    press(host, True)
    check("edge-детект: тишина", paw.calls == [], str(paw.calls))

    print("4) Отпускание гасит")
    press(host, False)
    check("led(off)", paw.calls == [("led", 0)], str(paw.calls))

    print("5) Каждое нажатие — следующий цвет")
    paw.calls.clear()
    expected = []
    for step in range(7):
        press(host, True)
        press(host, False)
        expected.append(("blink", (1 + step) % 7 + 1, 0, 1))
        expected.append(("led", 0))
    check("цикл цветов", paw.calls == expected, f"{paw.calls}")
    check("после 7 нажатий снова жёлтый", expected[12][1] == 1, str(expected[12]))

    print("6) shutdown гасит свет")
    paw.calls.clear()
    host.stop()
    check("led(off) при остановке", ("led", 0) in paw.calls, str(paw.calls))
    check("shutdown залогирован", any("button_blink остановлен" in line for line in engine.logs))

    print("7) Ошибки модуля изолированы")
    bad_engine = FakeEngine()
    bad_host = ModuleHost(bad_engine, str(MODULE))
    bad_host.start()

    def boom(app, dt):
        raise RuntimeError("boom")

    bad_host.module.tick = boom
    for _ in range(ModuleHost.MAX_ERRORS + 2):
        bad_host.tick(16.0)
    check("ошибки посчитаны", bad_host.errors >= ModuleHost.MAX_ERRORS, str(bad_host.errors))
    check("модуль отключён после лимита", bad_host.disabled)
    check("приложение живо", True)

    print("8) Насос событий движка")
    real = Engine()
    try:
        paw2 = FakePaw()
        real.pawprints["pawprint-1"] = paw2  # type: ignore[assignment]
        real_host = ModuleHost(real, str(MODULE))
        real_host.start()
        real._module_host = real_host
        real._events.put(("frame", "pawprint-1", RawFrame(button_pressed=True)))
        real._events.put(("frame", "pawprint-1", RawFrame(button_pressed=True)))
        real.pump_module_events()
        check("событие доехало через очередь", paw2.calls == [("blink", 1, 0, 1)], str(paw2.calls))
        real.stop()
        check("stop погасил свет", paw2.calls[-1] == ("led", 0), str(paw2.calls))
    finally:
        real.stop()

    print("9) UI: путь из поля, диалог и статус модуля")
    import ui.main_window as main_window  # noqa: E402
    from ui.main_window import DGMainWindow  # noqa: E402

    window = DGMainWindow(Engine())
    window.withdraw()
    try:
        window.engine.start()
        window._load_module_path(str(MODULE))
        check("модуль подхвачен из поля", window.engine.module_name == "button_blink.py", str(window.engine.module_name))
        check(
            "статус в UI",
            window.module_status_var.get() == "модуль: button_blink.py",
            window.module_status_var.get(),
        )

        captured: dict = {}

        def fake_dialog(**kwargs):
            captured.update(kwargs)
            return str(MODULE)

        original = main_window.filedialog.askopenfilename
        main_window.filedialog.askopenfilename = fake_dialog
        try:
            window.user_module_var.set("")
            window._on_load_user_module()
        finally:
            main_window.filedialog.askopenfilename = original

        check("диалог с фильтром .py", "*.py" in str(captured.get("filetypes")), str(captured.get("filetypes")))
        check("путь из диалога подставлен", window.user_module_var.get() == str(MODULE))
        check("модуль перезагружен", window.engine.module_name == "button_blink.py")

        window.engine.stop()
        check("после stop модуль снят", window.engine.module_name is None, str(window.engine.module_name))
    finally:
        window.destroy()

    print("10) Таймеры модуля")
    timer_engine = Engine()
    try:
        timer_host = ModuleHost(timer_engine, str(MODULE))
        timer_host.start()
        timer_engine._module_host = timer_host
        fired: list[str] = []
        timer_host.app.after(40, lambda: fired.append("once"))
        timer_host.app.every(25, lambda: fired.append("tick"))
        time.sleep(0.2)
        timer_engine.pump_module_events()
        check("однократный таймер сработал", "once" in fired, str(fired))
        check("повторяющийся сработал", fired.count("tick") >= 2, str(fired))
        timer_host.stop()
        before = len(fired)
        time.sleep(0.15)
        timer_engine.pump_module_events()
        check("после stop таймеры сняты", len(fired) == before, f"{before} -> {len(fired)}")
    finally:
        timer_engine.stop()

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
