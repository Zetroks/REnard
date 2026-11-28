"""Проверка виджетов окна модуля: тачпад, поле, пилюля, кнопка, раскладки.

Запуск:  python tools/smoke_module_ui.py
"""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

from engine.module import ModuleApp  # noqa: E402
from ui.main_window import apply_dark_theme  # noqa: E402
from ui.module_ui import ModuleWindow  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


def main() -> int:
    root = tk.Tk()
    root.withdraw()
    apply_dark_theme(root)

    window = ModuleWindow(SimpleNamespace(), "test", (400, 400))
    window.withdraw()
    try:
        calls: list[tuple] = []
        pad = window.touchpad(
            "зона",
            width=200,
            height=90,
            on_enter=lambda: calls.append(("enter",)),
            on_leave=lambda: calls.append(("leave",)),
            on_touch=lambda x, y: calls.append(("touch", round(x, 2), round(y, 2))),
            on_release=lambda x, y: calls.append(("release", round(x, 2), round(y, 2))),
        )
        field = window.field("Сила", value=10, minimum=0, maximum=100,
                             on_change=lambda value: calls.append(("field", value)))
        pill = window.pill("Режим", options=("slow", "fast"),
                           on_change=lambda value: calls.append(("pill", value)))
        button = window.button("Пуск",
                               on_click=lambda: calls.append(("click",)),
                               on_press=lambda: calls.append(("press",)),
                               on_release=lambda: calls.append(("release-btn",)))
        window.label("статус")

        print("1) Раскладка по умолчанию — квадратная сетка")
        cells = [(w.grid_info()["row"], w.grid_info()["column"]) for w in window._widgets]
        check("пять виджетов", len(cells) == 5, str(len(cells)))
        check("две колонки (round(sqrt(5)))", cells[:3] == [(0, 0), (0, 1), (1, 0)], str(cells[:3]))
        check("вторая строка начинается с нуля", cells[2] == (1, 0), str(cells[2]))

        print("2) Раскладки column и row")
        window.layout("column")
        check("column: все в колонке 0", all(w.grid_info()["column"] == 0 for w in window._widgets))
        window.layout("row")
        check("row: все в строке 0", all(w.grid_info()["row"] == 0 for w in window._widgets))
        window.layout("grid")

        print("3) Тачпад отдаёт координаты 0..1")
        check("relative(100,45) = 0.5/0.5", pad.relative(100, 45) == (0.5, 0.5), str(pad.relative(100, 45)))
        check("relative(-10, 500) зажимается", pad.relative(-10, 500) == (0.0, 1.0), str(pad.relative(-10, 500)))

        calls.clear()
        pad._handle_enter()
        pad._handle_press(SimpleNamespace(x=100, y=45))
        pad._handle_release(SimpleNamespace(x=0, y=90))
        pad._handle_leave()
        check(
            "enter/touch/release/leave",
            calls
            == [
                ("enter",),
                ("touch", 0.5, 0.5),
                ("release", 0.0, 1.0),
                ("leave",),
            ],
            str(calls),
        )
        check("последняя позиция запомнена", pad.last_point == (0.0, 1.0), str(pad.last_point))
        check("get_rel_mouse_pos", pad.get_rel_mouse_pos() == (0.0, 1.0))

        print("4) Поле и пилюля")
        calls.clear()
        field.set(42)
        check("set без notify не дёргает", calls == [], str(calls))
        field.set(55, notify=True)
        check("изменение сообщает", calls == [("field", 55)], str(calls))
        check("get возвращает значение", field.get() == 55, str(field.get()))

        calls.clear()
        pill.set("fast", notify=True)
        check("пилюля переключилась", pill.get() == "fast" and calls == [("pill", "fast")], str(calls))
        check("маркер выбранного", pill._buttons["fast"].cget("text").startswith("●"), pill._buttons["fast"].cget("text"))
        pill.set("нет-такого", notify=True)
        check("неизвестный вариант игнорируется", pill.get() == "fast")

        print("5) Кнопка")
        calls.clear()
        button.button.invoke()
        check("click", calls == [("click",)], str(calls))
        button.button.event_generate("<ButtonPress-1>", x=2, y=2)
        check("press-биндинг на месте", bool(button.button.bind("<ButtonPress-1>")))

        print("6) Группа, слайдер, бар")
        group = window.group("Группа")
        check("группа добавлена в окно", group in window._widgets)
        group.button("внутри", on_click=lambda: calls.append(("inner",)))
        slider = group.slider(
            "Слайдер", value=30, minimum=0, maximum=100,
            on_change=lambda value: calls.append(("slider", value)),
        )
        bar = group.bar("Полоса", value=20, maximum=100)
        check("три виджета в группе", len(group._widgets) == 3, str(len(group._widgets)))

        calls.clear()
        slider.set(75, notify=True)
        check("слайдер set/get", slider.get() == 75 and ("slider", 75) in calls, str(calls))
        bar.set(60)
        check("бар set/get", int(bar.get()) == 60, str(bar.get()))
        group.layout("row")
        check("группа меняет раскладку", group._layout == "row")

        print("7) Колесо мыши по слайдеру")
        slider.set(30)
        slider.scale.event_generate("<MouseWheel>", delta=120)
        check("щелчок вверх: +шаг", slider.get() == 31, str(slider.get()))
        slider.scale.event_generate("<MouseWheel>", delta=-120)
        check("щелчок вниз: -шаг", slider.get() == 30, str(slider.get()))
        slider.set(100)
        slider.scale.event_generate("<MouseWheel>", delta=120)
        check("не выходит за максимум", slider.get() == 100, str(slider.get()))

        fine = group.slider("Тонкий", value=1.0, minimum=0.0, maximum=2.0, step=0.1, decimals=1)
        fine.scale.event_generate("<MouseWheel>", delta=120)
        check("дробный шаг 0.1", abs(fine.get() - 1.1) < 1e-6, str(fine.get()))

        print("8) Закрытие окна")
        closed: list[bool] = []
        window.on_close(lambda: closed.append(True))
        window.close()
        check("колбэк закрытия", closed == [True], str(closed))
        check("окно помечено закрытым", window.closed is True)
        check("окно уничтожено", not window.winfo_exists())

        print("8) PawSelector и ручная раскладка")

        class FakePaw:
            def __init__(self, color: int) -> None:
                self.connected = True
                self.led_color = color

        class FakeEngine:
            def __init__(self) -> None:
                self.pawprints = {
                    "pawprint-1": FakePaw(1),
                    "pawprint-2": FakePaw(2),
                }

            def get_pawprint(self, key):
                return self.pawprints.get(key)

        picker_window = ModuleWindow(FakeEngine(), "picker", (320, 220))
        picker_window.withdraw()
        try:
            picked: list = []
            selector = picker_window.paw_selector(
                "Устройство", on_change=lambda key: picked.append(key)
            )
            check("две фишки по числу устройств", len(selector._chips) == 2, str(len(selector._chips)))
            check("первый выбран по умолчанию", selector.get() == "pawprint-1", str(selector.get()))
            selector.set("pawprint-2", notify=True)
            check("выбор сообщает", picked == ["pawprint-2"], str(picked))
            selector.set("pawprint-9", notify=True)
            check("неизвестное устройство игнорируется", selector.get() == "pawprint-2")
        finally:
            picker_window.close()

        free_window = ModuleWindow(None, "free", (300, 300))
        free_window.withdraw()
        try:
            pad2 = free_window.touchpad("свободно")
            free_window.free(pad2, 0.0, 0.0, 0.5, 0.5)
            info = pad2.place_info()
            check("ручной режим включён", free_window._layout == "free")
            check("relwidth 0.5", abs(float(info["relwidth"]) - 0.5) < 1e-6, str(info.get("relwidth")))
            check("relheight 0.5", abs(float(info["relheight"]) - 0.5) < 1e-6, str(info.get("relheight")))
        finally:
            free_window.close()

        print("9) app.window и закрытие сессии")
        app = ModuleApp(SimpleNamespace())
        extra = app.window("extra", (200, 200))
        extra.withdraw()
        check("окно зарегистрировано", len(app.windows) == 1, str(len(app.windows)))
        app.close_windows()
        check("close_windows закрыл всё", len(app.windows) == 0 and extra.closed)

        print("10) Закрытие окна останавливает сессию модуля")
        from engine import Engine  # noqa: E402

        engine = Engine()
        original_stop = engine.stop_user_module
        stop_calls: list[bool] = []

        def counting_stop() -> None:
            stop_calls.append(True)
            original_stop()

        engine.stop_user_module = counting_stop
        session_window = None
        try:
            engine.start()
            engine.set_user_module(str(ROOT / "user_logic" / "ui_demo.py"))
            host = engine._module_host
            check("модуль загружен", host is not None and host.module is not None)
            check("окно модуля создано", len(host.app.windows) == 1, str(len(host.app.windows)))
            session_window = host.app.windows[0]
            session_window.withdraw()

            protocol = session_window.protocol("WM_DELETE_WINDOW")
            check("WM_DELETE_WINDOW привязан", bool(protocol), str(protocol))
            callback_errors: list = []
            original_report = root.report_callback_exception
            root.report_callback_exception = (
                lambda exc, value, tb: callback_errors.append(value)
            )
            try:
                root.tk.call(protocol)  # simulate the title-bar close
            finally:
                root.report_callback_exception = original_report
            check("протокол закрытия без исключений", not callback_errors, repr(callback_errors))
            check("окно закрыто", session_window.closed)
            check("сессия остановлена", engine.module_name is None, str(engine.module_name))
            check("stop_user_module вызван один раз", stop_calls == [True], str(stop_calls))

            # An engine-driven close (host.stop -> close_windows) must not ask
            # the engine to stop the session again.
            engine.set_user_module(str(ROOT / "user_logic" / "ui_demo.py"))
            host2 = engine._module_host
            driven_window = host2.app.windows[0]
            driven_window.withdraw()
            engine.stop()
            check("engine-driven close закрыл окно", driven_window.closed)
            check("engine-driven close не повторил stop", stop_calls == [True], str(stop_calls))
        finally:
            engine.stop_user_module = original_stop
            try:
                engine.stop()
            except Exception:  # noqa: BLE001
                pass
    finally:
        try:
            window.destroy()
        except tk.TclError:
            pass
        root.destroy()

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
