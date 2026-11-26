"""Проверка калибратора PawPrint: строки устройств, запись диапазонов и дистанция.

Запуск:  python tools/smoke_calibrator.py
"""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

from engine import ModuleApp, RawFrame, sandbox  # noqa: E402
from ui.main_window import PAWPRINT_COLORS, apply_dark_theme  # noqa: E402
from ui.module_ui import ModuleWindow, PawCalibrator  # noqa: E402

FAILURES: list[str] = []
DEMO = ROOT / "user_logic" / "calibrator_demo.py"


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


class FakePaw:
    def __init__(self, color: int = 1) -> None:
        self.connected = True
        self.led_color = color
        self.raw_frame = None

    def feed(self, x: float, y: float, z: float) -> None:
        self.raw_frame = RawFrame(angle_x=x, angle_y=y, angle_z=z)


class FakeEngine:
    def __init__(self) -> None:
        self.pawprints: dict[str, FakePaw] = {}
        self.logs: list[str] = []

    def get_pawprint(self, key):
        return self.pawprints.get(key)

    def log(self, message: str) -> None:
        self.logs.append(message)


def feed(engine: FakeEngine, key: str, x: float, y: float, z: float) -> None:
    engine.pawprints[key].feed(x, y, z)


def main() -> int:
    root = tk.Tk()
    root.withdraw()
    apply_dark_theme(root)

    engine = FakeEngine()
    engine.pawprints = {"pawprint-1": FakePaw(1), "pawprint-2": FakePaw(2)}
    window = ModuleWindow(engine, "calibrator", (520, 420))
    window.withdraw()

    try:
        calibrator = window.paw_calibrator("Paws")
        check("виджет создан", isinstance(calibrator, PawCalibrator))
        check("engine проброшен", calibrator.engine is engine)

        print("1) Строки устройств, цвет и чекбоксы")
        check("две строки", len(calibrator._rows) == 2, str(list(calibrator._rows)))
        check(
            "оба устройства включены по умолчанию",
            calibrator.included_keys() == ["pawprint-1", "pawprint-2"],
            str(calibrator.included_keys()),
        )
        swatch = next(
            child
            for child in calibrator._rows["pawprint-1"].winfo_children()
            if isinstance(child, tk.Canvas)
        )
        fill = swatch.itemcget(swatch.find_all()[0], "fill")
        check(
            "квадрат цвета индикатора",
            fill == PAWPRINT_COLORS[1],
            f"{fill} != {PAWPRINT_COLORS[1]}",
        )
        pos1_button, pos2_button = calibrator._buttons["pawprint-1"]
        check(
            "подписи кнопок",
            pos1_button.cget("text") == "Calibrate pos 1"
            and pos2_button.cget("text") == "Calibrate pos 2",
            f"{pos1_button.cget('text')!r} / {pos2_button.cget('text')!r}",
        )

        calibrator.set_included("pawprint-2", False)
        check(
            "исключение устройства",
            calibrator.included_keys() == ["pawprint-1"],
            str(calibrator.included_keys()),
        )
        calibrator.set_included("pawprint-2", True)
        check(
            "возврат в калибровку",
            calibrator.included_keys() == ["pawprint-1", "pawprint-2"],
            str(calibrator.included_keys()),
        )

        pos1_button.event_generate("<ButtonPress-1>", x=2, y=2)
        check("кнопка начинает удержание", calibrator._recording == "pos1", str(calibrator._recording))
        pos1_button.event_generate("<ButtonRelease-1>", x=2, y=2)
        check("кнопка завершает удержание", calibrator._recording is None, str(calibrator._recording))

        print("2) Запись min/max во время удержания")
        feed(engine, "pawprint-1", -10, -10, -10)
        feed(engine, "pawprint-2", 10, 10, 10)
        calibrator._start_calibration("pos1")
        for step in range(11):
            value = -10 + step * 2
            other = 10 + step * 2
            feed(engine, "pawprint-1", value, value, value)
            feed(engine, "pawprint-2", other, other, other)
            calibrator.refresh()
        calibrator._stop_calibration()
        boxes = calibrator.ranges()
        box1 = boxes["pawprint-1"]["pos1"]
        box2 = boxes["pawprint-2"]["pos1"]
        check(
            "pawprint-1: x/y/z -10..10",
            (box1["x_min"], box1["x_max"]) == (-10.0, 10.0)
            and (box1["y_min"], box1["y_max"]) == (-10.0, 10.0)
            and (box1["z_min"], box1["z_max"]) == (-10.0, 10.0),
            str(box1),
        )
        check(
            "pawprint-2: x/y/z 10..30",
            (box2["x_min"], box2["x_max"]) == (10.0, 30.0),
            str(box2),
        )
        check("образцы посчитаны", box1["samples"] > 1, str(box1["samples"]))
        check("pos2 ещё не калиброван", "pos2" not in boxes["pawprint-1"])

        print("3) Внутри рамки дистанция отрицательная")
        feed(engine, "pawprint-1", 0, 0, 0)
        feed(engine, "pawprint-2", 20, 20, 20)
        calibrator.refresh()
        check("два внутри: -10 + -10", calibrator.distance("pos1") == -20.0, str(calibrator.distance("pos1")))
        check(
            "подпись pos 1",
            calibrator.pos1_label.cget("text") == "pos 1 distance: -20.0",
            calibrator.pos1_label.cget("text"),
        )

        print("4) Снаружи дистанция положительная")
        feed(engine, "pawprint-1", 15, 0, 0)
        feed(engine, "pawprint-2", 20, 20, 20)
        calibrator.refresh()
        check(
            "один снаружи + один внутри: только плюс",
            calibrator.distance("pos1") == 5.0,
            str(calibrator.distance("pos1")),
        )
        feed(engine, "pawprint-1", 15, 15, 0)
        calibrator.refresh()
        check("сумма превышений по осям", calibrator.distance("pos1") == 10.0, str(calibrator.distance("pos1")))

        print("5) Исключённое устройство не участвует в дистанции")
        feed(engine, "pawprint-1", 0, 0, 0)
        calibrator.set_included("pawprint-2", False)
        calibrator.refresh()
        check("только pawprint-1", calibrator.distance("pos1") == -10.0, str(calibrator.distance("pos1")))
        calibrator.set_included("pawprint-2", True)
        calibrator.refresh()

        print("6) Вторая позиция хранится отдельно")
        feed(engine, "pawprint-1", 100, 100, 100)
        feed(engine, "pawprint-2", 200, 200, 200)
        calibrator._start_calibration("pos2")
        for step in range(11):
            feed(engine, "pawprint-1", 100 + step * 2, 100 + step * 2, 100 + step * 2)
            feed(engine, "pawprint-2", 200 + step * 2, 200 + step * 2, 200 + step * 2)
            calibrator.refresh()
        calibrator._stop_calibration()
        boxes = calibrator.ranges()
        check("pos2 записан", "pos2" in boxes["pawprint-1"])
        check(
            "pawprint-1 pos2 100..120",
            boxes["pawprint-1"]["pos2"]["x_min"] == 100.0
            and boxes["pawprint-1"]["pos2"]["x_max"] == 120.0,
            str(boxes["pawprint-1"]["pos2"]),
        )
        check(
            "pos1 не изменился",
            boxes["pawprint-1"]["pos1"]["x_min"] == -10.0,
            str(boxes["pawprint-1"]["pos1"]),
        )
        feed(engine, "pawprint-1", 110, 110, 110)
        feed(engine, "pawprint-2", 210, 210, 210)
        calibrator.refresh()
        check("pos2 внутри: -20", calibrator.distance("pos2") == -20.0, str(calibrator.distance("pos2")))
        check(
            "подпись pos 2",
            calibrator.pos2_label.cget("text") == "pos 2 distance: -20.0",
            calibrator.pos2_label.cget("text"),
        )
        copy = calibrator.ranges()
        copy["pawprint-1"]["pos1"]["x_min"] = 999
        check("ranges отдаёт копию", calibrator.ranges()["pawprint-1"]["pos1"]["x_min"] == -10.0)

        print("7) Новое устройство подхватывается refresh")
        engine.pawprints["pawprint-3"] = FakePaw(3)
        calibrator.refresh()
        check("три строки", len(calibrator._rows) == 3, str(list(calibrator._rows)))
        check(
            "новое устройство включено",
            "pawprint-3" in calibrator.included_keys(),
            str(calibrator.included_keys()),
        )
        engine.pawprints.pop("pawprint-3")
        calibrator.refresh()
        check("отключённое устройство убрано", len(calibrator._rows) == 2)

        print("8) Без калибровки — прочерк")
        fresh_engine = FakeEngine()
        fresh_engine.pawprints = {"pawprint-1": FakePaw(1)}
        fresh_window = ModuleWindow(fresh_engine, "fresh", (400, 300))
        fresh_window.withdraw()
        try:
            fresh = fresh_window.paw_calibrator()
            feed(fresh_engine, "pawprint-1", 0, 0, 0)
            fresh.refresh()
            check("pos1 = –", fresh.pos1_label.cget("text") == "pos 1 distance: –", fresh.pos1_label.cget("text"))
            check("pos2 = –", fresh.pos2_label.cget("text") == "pos 2 distance: –", fresh.pos2_label.cget("text"))
            check(
                "distances = None",
                fresh.distances() == {"pos1": None, "pos2": None},
                str(fresh.distances()),
            )
            check("ranges пуст", fresh.ranges() == {}, str(fresh.ranges()))
        finally:
            fresh_window.close()

        print("9) Группа тоже умеет paw_calibrator")
        group = window.group("Group")
        changes: list[bool] = []
        grouped = group.paw_calibrator(on_change=lambda: changes.append(True))
        check("фабрика группы", isinstance(grouped, PawCalibrator))
        check("engine и там", grouped.engine is engine)
        grouped.set_included("pawprint-1", False)
        check("on_change вызван", changes == [True], str(changes))

        print("10) Showcase-модуль calibrator_demo")
        source = DEMO.read_text(encoding="utf-8")
        namespace = sandbox.build_namespace(DEMO, source)
        demo = sandbox.find_module(namespace, DEMO)
        check("класс найден", type(demo).__name__ == "CalibratorDemo", type(demo).__name__)

        demo_engine = FakeEngine()
        demo_engine.pawprints = {"pawprint-1": FakePaw(1)}
        app = ModuleApp(demo_engine)
        demo.init(app)
        try:
            check("окно Calibrator", demo.window.title() == "Calibrator", demo.window.title())
            check(
                "инструкция на месте",
                demo.instruction.cget("text")
                == (
                    "Hold Calibrate pos 1 while you move every included PawPrint "
                    "to position 1, then do the same for pos 2."
                ),
                demo.instruction.cget("text"),
            )
            check("виджет в окне", isinstance(demo.calibrator, PawCalibrator))
            check(
                "статус без калибровки",
                demo.status.cget("text") == "pos 1 distance: –    pos 2 distance: –",
                demo.status.cget("text"),
            )
            demo._refresh_status()
            check("таймер статуса не падает", demo.status.cget("text").startswith("pos 1 distance:"))
        finally:
            demo.shutdown(app)
            check(
                "shutdown залогирован",
                any("calibrator_demo stopped" in line for line in demo_engine.logs),
                str(demo_engine.logs[-1:]),
            )
            app.close_windows()

    finally:
        try:
            window.close()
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
