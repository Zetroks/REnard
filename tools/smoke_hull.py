"""Проверка HullCalibrator: кнопки-тумблеры, чипы include и отдельный 3D-график на устройство.

Запуск:  python tools/smoke_hull.py
"""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

from engine import ModuleApp, RawFrame, sandbox  # noqa: E402
from ui.main_window import DARK, PAWPRINT_COLORS, apply_dark_theme  # noqa: E402
from ui.module_ui import HullCalibrator, ModuleWindow  # noqa: E402

FAILURES: list[str] = []
DEMO = ROOT / "user_logic" / "hull_calibrator_demo.py"
CUBE = [(x, y, z) for x in (-10, 10) for y in (-10, 10) for z in (-10, 10)]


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


def descendants(widget):
    """Все дочерние виджеты рекурсивно."""
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def buttons(widget) -> list[ttk.Button]:
    return [child for child in descendants(widget) if isinstance(child, ttk.Button)]


def axis_texts(canvas) -> set[str]:
    """Подписи осей, нарисованные на 3D-холсте."""
    return {
        canvas.itemcget(item, "text")
        for item in canvas.find_withtag("axis_label")
        if canvas.type(item) == "text"
    }


def line_fills(canvas, tag: str) -> set[str]:
    """Цвета линий с указанным тегом."""
    return {
        canvas.itemcget(item, "fill")
        for item in canvas.find_withtag(tag)
        if canvas.type(item) == "line"
    }


def record_cube(
    calibrator: HullCalibrator,
    engine: FakeEngine,
    position: str,
    offsets: dict[str, tuple[float, float, float]],
    scale: float = 1.0,
) -> None:
    """Записать куб для каждого устройства из offsets (ключ -> центр)."""
    calibrator._start_calibration(position)
    for corner in CUBE:
        for key, centre in offsets.items():
            feed(
                engine,
                key,
                centre[0] + corner[0] * scale,
                centre[1] + corner[1] * scale,
                centre[2] + corner[2] * scale,
            )
        calibrator.refresh()
    calibrator._stop_calibration()


def main() -> int:
    root = tk.Tk()
    root.withdraw()
    apply_dark_theme(root)

    engine = FakeEngine()
    engine.pawprints = {"pawprint-1": FakePaw(1), "pawprint-2": FakePaw(2)}
    window = ModuleWindow(engine, "hull", (620, 520))
    window.withdraw()

    try:
        calibrator = window.paw_hull_calibrator("Hull")
        check("виджет создан", isinstance(calibrator, HullCalibrator))
        check("engine проброшен", calibrator.engine is engine)

        print("1) Макет: две кнопки-тумблера, чипы include, два 3D-вида")
        check("две строки устройств", len(calibrator._rows) == 2, str(list(calibrator._rows)))
        check(
            "оба устройства включены по умолчанию",
            calibrator.included_keys() == ["pawprint-1", "pawprint-2"],
            str(calibrator.included_keys()),
        )
        check(
            "pos_buttons: ровно две позиции",
            len(calibrator.pos_buttons) == 2
            and set(calibrator.pos_buttons) == {"pos1", "pos2"},
            str(list(calibrator.pos_buttons)),
        )
        widget_buttons = buttons(calibrator)
        check(
            "в виджете ровно две ttk.Button",
            len(widget_buttons) == 2,
            str([b.cget("text") for b in widget_buttons]),
        )
        check(
            "подписи кнопок",
            [b.cget("text") for b in widget_buttons]
            == ["Calibrate pos 1", "Calibrate pos 2"],
            str([b.cget("text") for b in widget_buttons]),
        )
        check(
            "кнопки стоят в верхней панели",
            [b.cget("text") for b in buttons(calibrator.toolbar)]
            == ["Calibrate pos 1", "Calibrate pos 2"],
            str([b.cget("text") for b in buttons(calibrator.toolbar)]),
        )
        row = calibrator._rows["pawprint-1"]
        row_children = row.winfo_children()
        check(
            "в чипе только квадрат цвета и чекбокс",
            len(row_children) == 2
            and any(isinstance(child, tk.Canvas) for child in row_children)
            and any(isinstance(child, ttk.Checkbutton) for child in row_children),
            str([type(child).__name__ for child in row_children]),
        )
        swatch = next(child for child in row_children if isinstance(child, tk.Canvas))
        fill = swatch.itemcget(swatch.find_all()[0], "fill")
        check(
            "квадрат цвета индикатора",
            fill == PAWPRINT_COLORS[1],
            f"{fill} != {PAWPRINT_COLORS[1]}",
        )

        check(
            "холст на каждое устройство",
            set(calibrator.canvases) == {"pawprint-1", "pawprint-2"}
            and all(isinstance(canvas, tk.Canvas) for canvas in calibrator.canvases.values()),
            str(list(calibrator.canvases)),
        )
        check(
            "холсты в тёмной палитре с рамкой",
            all(
                canvas.cget("bg") == DARK["panel"]
                and canvas.cget("highlightbackground") == DARK["border"]
                for canvas in calibrator.canvases.values()
            ),
            str([canvas.cget("bg") for canvas in calibrator.canvases.values()]),
        )
        check(
            "холсты 180x180",
            all(
                (int(canvas.cget("width")), int(canvas.cget("height")))
                == (HullCalibrator.VIEW_SIZE, HullCalibrator.VIEW_SIZE)
                for canvas in calibrator.canvases.values()
            ),
            str([(c.cget("width"), c.cget("height")) for c in calibrator.canvases.values()]),
        )
        check(
            "подпись холста: имя устройства",
            all(
                key in calibrator.captions[key].cget("text")
                for key in ("pawprint-1", "pawprint-2")
            ),
            str([label.cget("text") for label in calibrator.captions.values()]),
        )
        check(
            "оси X/Y/Z на каждом холсте",
            all(
                axis_texts(canvas) == {"X", "Y", "Z"}
                for canvas in calibrator.canvases.values()
            ),
            str([axis_texts(canvas) for canvas in calibrator.canvases.values()]),
        )
        check(
            "подписи дистанции снизу",
            calibrator.pos1_label.cget("text") == "pos 1 distance: –"
            and calibrator.pos2_label.cget("text") == "pos 2 distance: –",
            f"{calibrator.pos1_label.cget('text')!r} / {calibrator.pos2_label.cget('text')!r}",
        )
        check(
            "проекция центра в центр холста",
            HullCalibrator._project((0.0, 0.0, 0.0), 180, 180) == (90.0, 90.0),
            str(HullCalibrator._project((0.0, 0.0, 0.0), 180, 180)),
        )

        print("2) Кнопка-тумблер: клик начинает, повторный клик останавливает")
        pos1_button = calibrator.pos_buttons["pos1"]
        pos2_button = calibrator.pos_buttons["pos2"]
        pos1_button.invoke()
        check("клик начинает запись", calibrator._recording == "pos1", str(calibrator._recording))
        check(
            "подпись стала Stop pos 1",
            pos1_button.cget("text") == "Stop pos 1",
            pos1_button.cget("text"),
        )
        check(
            "вторая кнопка не изменилась",
            pos2_button.cget("text") == "Calibrate pos 2",
            pos2_button.cget("text"),
        )
        pos1_button.invoke()
        check("повторный клик останавливает", calibrator._recording is None, str(calibrator._recording))
        check(
            "подпись вернулась к Calibrate pos 1",
            pos1_button.cget("text") == "Calibrate pos 1",
            pos1_button.cget("text"),
        )
        check("без кадров облака не пишутся", calibrator.ranges() == {}, str(calibrator.ranges()))

        print("3) Взаимоисключение: старт pos 1 останавливает pos 2 и наоборот")
        calibrator._start_calibration("pos1")
        calibrator._start_calibration("pos2")
        check("pos 2 пишется", calibrator._recording == "pos2", str(calibrator._recording))
        check(
            "подписи при записи pos 2",
            pos1_button.cget("text") == "Calibrate pos 1"
            and pos2_button.cget("text") == "Stop pos 2",
            f"{pos1_button.cget('text')!r} / {pos2_button.cget('text')!r}",
        )
        calibrator._stop_calibration()
        check("pos 2 остановлен", calibrator._recording is None, str(calibrator._recording))
        calibrator._start_calibration("pos9")
        check("неизвестная позиция игнорируется", calibrator._recording is None, str(calibrator._recording))

        print("4) Накапливаются только включённые и только приславшие кадры")
        excl_engine = FakeEngine()
        excl_engine.pawprints = {
            "pawprint-1": FakePaw(1),
            "pawprint-2": FakePaw(2),
            "pawprint-3": FakePaw(3),
        }
        excl_window = ModuleWindow(excl_engine, "excl", (520, 420))
        excl_window.withdraw()
        try:
            excl = excl_window.paw_hull_calibrator()
            excl.set_included("pawprint-2", False)
            check(
                "исключение устройства",
                "pawprint-1" in excl.included_keys()
                and "pawprint-2" not in excl.included_keys(),
                str(excl.included_keys()),
            )
            feed(excl_engine, "pawprint-1", -20, -20, -20)
            feed(excl_engine, "pawprint-2", 100, 100, 100)
            excl._start_calibration("pos1")
            for step in range(6):
                feed(excl_engine, "pawprint-1", -20 + step * 4, -20, -20)
                feed(excl_engine, "pawprint-2", 100 + step * 10, 100, 100)
                excl.refresh()
            excl._stop_calibration()
            clouds = excl.ranges()
            check(
                "включённое устройство накоплено",
                "pawprint-1" in clouds and len(clouds["pawprint-1"]["pos1"]) >= 6,
                str({k: {p: len(v) for p, v in d.items()} for k, d in clouds.items()}),
            )
            check("исключённое устройство не накоплено", "pawprint-2" not in clouds, str(list(clouds)))
            check("устройство без кадров не сохранено", "pawprint-3" not in clouds, str(list(clouds)))
            check(
                "вторая позиция не тронута",
                "pos2" not in clouds["pawprint-1"],
                str(list(clouds["pawprint-1"])),
            )
            copy = excl.ranges()
            copy["pawprint-1"]["pos1"].append((999, 999, 999))
            check(
                "ranges отдаёт копию",
                len(excl.ranges()["pawprint-1"]["pos1"]) == len(clouds["pawprint-1"]["pos1"]),
            )
        finally:
            excl_window.close()

        print("5) Выпуклая оболочка куба: центр — минус, снаружи — плюс")
        cube_engine = FakeEngine()
        cube_engine.pawprints = {"pawprint-1": FakePaw(1)}
        cube_window = ModuleWindow(cube_engine, "cube", (520, 420))
        cube_window.withdraw()
        try:
            cube = cube_window.paw_hull_calibrator()
            feed(cube_engine, "pawprint-1", *CUBE[0])
            cube._start_calibration("pos1")
            for corner in CUBE:
                feed(cube_engine, "pawprint-1", *corner)
                cube.refresh()
            cube_canvas = cube.canvases["pawprint-1"]
            live = cube_canvas.find_withtag("live")
            check(
                "во время записи рисуются живые точки",
                len(live) > 0 and all(cube_canvas.type(item) == "oval" for item in live),
                str([cube_canvas.type(item) for item in live][:5]),
            )
            cube._stop_calibration()

            cloud = cube.ranges()["pawprint-1"]["pos1"]
            check("точки куба накоплены", len(cloud) >= 8, str(len(cloud)))
            hull = cube._hulls["pawprint-1"]["pos1"]
            check("вершины оболочки", len(hull["vertices"]) == 8, str(len(hull["vertices"])))
            check("шесть плоскостей куба", len(hull["facets"]) == 6, str(len(hull["facets"])))
            check("рёбра каркаса", len(hull["edges"]) == 24, str(len(hull["edges"])))
            check(
                "после остановки живые точки убраны",
                not cube_canvas.find_withtag("live"),
                str(len(cube_canvas.find_withtag("live"))),
            )
            check(
                "после остановки рисуется каркас",
                len(cube_canvas.find_withtag("hull")) == 24,
                str(len(cube_canvas.find_withtag("hull"))),
            )
            check(
                "каркас в цвете устройства",
                line_fills(cube_canvas, "pos1") == {PAWPRINT_COLORS[1]},
                str(line_fills(cube_canvas, "pos1")),
            )
            current = cube_canvas.find_withtag("current")
            check(
                "текущая точка на холсте",
                len(current) == 1 and cube_canvas.type(current[0]) == "oval",
                str(current),
            )
            proj = cube_canvas.find_withtag("proj")
            check(
                "три проекции на базовые плоскости",
                len(proj) == 3
                and all(
                    cube_canvas.type(item) == "oval"
                    and cube_canvas.itemcget(item, "fill") == ""
                    for item in proj
                ),
                str([(cube_canvas.type(i), cube_canvas.itemcget(i, "fill")) for i in proj]),
            )
            shadow = cube_canvas.find_withtag("shadow")
            check(
                "три пунктирные направляющие",
                len(shadow) == 3
                and all(
                    cube_canvas.type(item) == "line"
                    and cube_canvas.itemcget(item, "dash") != ""
                    for item in shadow
                ),
                str([(cube_canvas.type(i), cube_canvas.itemcget(i, "dash")) for i in shadow]),
            )

            direct = HullCalibrator._convex_hull(CUBE)
            check("у куба 6 граней", len(direct["facets"]) == 6, str(len(direct["facets"])))
            check(
                "центр куба: -10",
                HullCalibrator._hull_distance((0.0, 0.0, 0.0), direct) == -10.0,
                str(HullCalibrator._hull_distance((0.0, 0.0, 0.0), direct)),
            )
            check(
                "точка на грани: 0",
                abs(HullCalibrator._hull_distance((10.0, 0.0, 0.0), direct)) < 1e-9,
                str(HullCalibrator._hull_distance((10.0, 0.0, 0.0), direct)),
            )
            outside = HullCalibrator._hull_distance((100.0, 100.0, 100.0), direct)
            check("снаружи положительная", outside is not None and outside > 0, str(outside))

            many = [
                (i % 128 - 64, (i * 7) % 128 - 64, (i * 13) % 128 - 64)
                for i in range(500)
            ]
            sampled = HullCalibrator._downsample(many)
            check("даунсэмпл не больше 60", len(sampled) <= 60, str(len(sampled)))
            check(
                "крайние точки сохранены",
                min(p[0] for p in sampled) == min(p[0] for p in many)
                and max(p[0] for p in sampled) == max(p[0] for p in many)
                and min(p[1] for p in sampled) == min(p[1] for p in many)
                and max(p[1] for p in sampled) == max(p[1] for p in many)
                and min(p[2] for p in sampled) == min(p[2] for p in many)
                and max(p[2] for p in sampled) == max(p[2] for p in many),
                str(len(sampled)),
            )

            feed(cube_engine, "pawprint-1", 0, 0, 0)
            cube.refresh()
            check("дистанция в центре -10", cube.distance("pos1") == -10.0, str(cube.distance("pos1")))
            check(
                "подпись pos 1",
                cube.pos1_label.cget("text") == "pos 1 distance: -10.0",
                cube.pos1_label.cget("text"),
            )
            feed(cube_engine, "pawprint-1", 100, 100, 100)
            cube.refresh()
            check("дистанция снаружи плюс", (cube.distance("pos1") or 0) > 0, str(cube.distance("pos1")))
            check(
                "подпись снаружи без прочерка",
                cube.pos1_label.cget("text").startswith("pos 1 distance: ")
                and "–" not in cube.pos1_label.cget("text"),
                cube.pos1_label.cget("text"),
            )
            check("pos2 не калиброван", cube.distance("pos2") is None, str(cube.distance("pos2")))
            check(
                "подпись pos 2 — прочерк",
                cube.pos2_label.cget("text") == "pos 2 distance: –",
                cube.pos2_label.cget("text"),
            )
        finally:
            cube_window.close()

        print("5b) Отдельный график на каждое устройство: обе оболочки, точка, проекции")
        graph_engine = FakeEngine()
        graph_engine.pawprints = {"pawprint-1": FakePaw(1), "pawprint-2": FakePaw(2)}
        graph_window = ModuleWindow(graph_engine, "graph", (620, 520))
        graph_window.withdraw()
        try:
            graph = graph_window.paw_hull_calibrator()
            centres = {
                "pawprint-1": (0.0, 0.0, 0.0),
                "pawprint-2": (100.0, 100.0, 100.0),
            }
            record_cube(graph, graph_engine, "pos1", centres)
            record_cube(graph, graph_engine, "pos2", centres, scale=2.0)
            feed(graph_engine, "pawprint-1", 0, 0, 0)
            feed(graph_engine, "pawprint-2", 100, 100, 100)
            graph.refresh()

            check(
                "холст на устройство в сетке",
                set(graph.canvases) == {"pawprint-1", "pawprint-2"}
                and len(graph.canvases) == len(graph._rows),
                str(list(graph.canvases)),
            )
            for key, color_index in (("pawprint-1", 1), ("pawprint-2", 2)):
                canvas = graph.canvases[key]
                base = PAWPRINT_COLORS[color_index]
                pos1_lines = [
                    item
                    for item in canvas.find_withtag("pos1")
                    if canvas.type(item) == "line"
                ]
                pos2_lines = [
                    item
                    for item in canvas.find_withtag("pos2")
                    if canvas.type(item) == "line"
                ]
                check(
                    f"{key}: оболочка pos 1 в цвете устройства",
                    len(pos1_lines) == 24
                    and {canvas.itemcget(item, "fill") for item in pos1_lines} == {base},
                    str({canvas.itemcget(item, "fill") for item in pos1_lines}),
                )
                pos2_fills = {canvas.itemcget(item, "fill") for item in pos2_lines}
                check(
                    f"{key}: оболочка pos 2 — вариант цвета",
                    len(pos2_lines) == 24
                    and len(pos2_fills) == 1
                    and base not in pos2_fills,
                    f"{len(pos2_lines)} {pos2_fills} vs {base}",
                )
                current = canvas.find_withtag("current")
                check(
                    f"{key}: текущая точка",
                    len(current) == 1 and canvas.type(current[0]) == "oval",
                    str(current),
                )
                current_fill = canvas.itemcget(current[0], "fill") if current else ""
                check(
                    f"{key}: текущая точка яркая",
                    bool(current_fill) and current_fill not in (base, ""),
                    current_fill,
                )
                proj = canvas.find_withtag("proj")
                check(
                    f"{key}: три проекции на базовые плоскости",
                    len(proj) == 3
                    and all(
                        canvas.type(item) == "oval"
                        and canvas.itemcget(item, "fill") == ""
                        for item in proj
                    ),
                    str([(canvas.type(i), canvas.itemcget(i, "fill")) for i in proj]),
                )
                shadow = canvas.find_withtag("shadow")
                check(
                    f"{key}: три пунктирные направляющие",
                    len(shadow) == 3
                    and all(
                        canvas.type(item) == "line"
                        and canvas.itemcget(item, "dash") != ""
                        for item in shadow
                    ),
                    str([(canvas.type(i), canvas.itemcget(i, "dash")) for i in shadow]),
                )
                check(
                    f"{key}: оси X/Y/Z",
                    axis_texts(canvas) == {"X", "Y", "Z"},
                    str(axis_texts(canvas)),
                )
                caption = graph.captions[key].cget("text")
                check(
                    f"{key}: подпись с дистанциями",
                    "pos 1: -10.0" in caption and "pos 2: -20.0" in caption,
                    caption,
                )

            check(
                "pos 1 агрегат не изменился",
                graph.distance("pos1") == -20.0,
                str(graph.distance("pos1")),
            )
            check(
                "pos 2 агрегат не изменился",
                graph.distance("pos2") == -40.0,
                str(graph.distance("pos2")),
            )
            check(
                "подписи дистанций снизу",
                graph.pos1_label.cget("text") == "pos 1 distance: -20.0"
                and graph.pos2_label.cget("text") == "pos 2 distance: -40.0",
                f"{graph.pos1_label.cget('text')!r} / {graph.pos2_label.cget('text')!r}",
            )

            canvas = graph.canvases["pawprint-1"]
            current = canvas.find_withtag("current")
            before = canvas.coords(current[0]) if current else []
            feed(graph_engine, "pawprint-1", 20, 0, 0)
            graph._tick()
            current = canvas.find_withtag("current")
            check(
                "тик 20 Гц двигает текущую точку",
                len(current) == 1 and canvas.coords(current[0]) != before,
                f"{before} -> {canvas.coords(current[0]) if current else None}",
            )
            check(
                "тик не дублирует проекции и каркас",
                len(canvas.find_withtag("proj")) == 3
                and len(canvas.find_withtag("shadow")) == 3
                and len(canvas.find_withtag("hull")) == 48,
                f"proj={len(canvas.find_withtag('proj'))} "
                f"shadow={len(canvas.find_withtag('shadow'))} "
                f"hull={len(canvas.find_withtag('hull'))}",
            )
        finally:
            graph_window.close()

        print("6) Агрегация: два внутри — сумма минусов, один снаружи — только плюс")
        agg_engine = FakeEngine()
        agg_engine.pawprints = {"pawprint-1": FakePaw(1), "pawprint-2": FakePaw(2)}
        agg_window = ModuleWindow(agg_engine, "agg", (620, 520))
        agg_window.withdraw()
        try:
            agg = agg_window.paw_hull_calibrator()
            record_cube(
                agg,
                agg_engine,
                "pos1",
                {"pawprint-1": (0.0, 0.0, 0.0), "pawprint-2": (100.0, 100.0, 100.0)},
            )
            feed(agg_engine, "pawprint-1", 0, 0, 0)
            feed(agg_engine, "pawprint-2", 100, 100, 100)
            agg.refresh()
            check("два внутри: -10 + -10", agg.distance("pos1") == -20.0, str(agg.distance("pos1")))
            check(
                "подпись агрегата",
                agg.pos1_label.cget("text") == "pos 1 distance: -20.0",
                agg.pos1_label.cget("text"),
            )

            hull2 = agg._hulls["pawprint-2"]["pos1"]
            outside2 = HullCalibrator._hull_distance((300.0, 300.0, 300.0), hull2)
            feed(agg_engine, "pawprint-1", 0, 0, 0)
            feed(agg_engine, "pawprint-2", 300, 300, 300)
            agg.refresh()
            total = agg.distance("pos1")
            check(
                "один снаружи: только положительное",
                outside2 is not None and total is not None and abs(total - outside2) < 1e-9,
                f"{total} != {outside2}",
            )
            check(
                "отрицательное внутри не прибавляется",
                total is not None and abs(total - (outside2 - 10.0)) > 1e-6,
                str(total),
            )

            hull1 = agg._hulls["pawprint-1"]["pos1"]
            outside1 = HullCalibrator._hull_distance((300.0, 300.0, 300.0), hull1)
            feed(agg_engine, "pawprint-1", 300, 300, 300)
            agg.refresh()
            check(
                "два снаружи: сумма плюсов",
                outside1 is not None
                and outside2 is not None
                and abs((agg.distance("pos1") or 0) - (outside1 + outside2)) < 1e-9,
                str(agg.distance("pos1")),
            )

            agg.set_included("pawprint-2", False)
            check(
                "исключённая оболочка не рисуется",
                bool(agg.canvases["pawprint-1"].find_withtag("hull"))
                and not agg.canvases["pawprint-2"].find_withtag("hull"),
                str(len(agg.canvases["pawprint-2"].find_withtag("hull"))),
            )
            feed(agg_engine, "pawprint-1", 0, 0, 0)
            feed(agg_engine, "pawprint-2", 300, 300, 300)
            agg.refresh()
            check("исключённое устройство не участвует", agg.distance("pos1") == -10.0, str(agg.distance("pos1")))
            agg.set_included("pawprint-2", True)
            agg.refresh()
            check(
                "возврат устройства в расчёт",
                abs((agg.distance("pos1") or 0) - outside2) < 1e-9,
                str(agg.distance("pos1")),
            )
        finally:
            agg_window.close()

        print("7) Позиции хранятся отдельно, смена позиции сохраняет предыдущую")
        sep_engine = FakeEngine()
        sep_engine.pawprints = {"pawprint-1": FakePaw(1), "pawprint-2": FakePaw(2)}
        sep_window = ModuleWindow(sep_engine, "sep", (620, 520))
        sep_window.withdraw()
        try:
            sep = sep_window.paw_hull_calibrator()
            feed(sep_engine, "pawprint-1", 0, 0, 0)
            feed(sep_engine, "pawprint-2", 100, 100, 100)
            sep._start_calibration("pos1")
            for corner in CUBE:
                feed(sep_engine, "pawprint-1", *corner)
                feed(
                    sep_engine,
                    "pawprint-2",
                    100 + corner[0],
                    100 + corner[1],
                    100 + corner[2],
                )
                sep.refresh()
            pos1_first = sep._rec_points["pawprint-1"][:2]

            sep._start_calibration("pos2")
            check("смена позиции: pos 2 пишется", sep._recording == "pos2", str(sep._recording))
            check(
                "pos 1 сохранён при смене",
                "pos1" in sep.ranges()["pawprint-1"],
                str(list(sep.ranges()["pawprint-1"])),
            )
            check(
                "подписи при смене",
                sep.pos_buttons["pos1"].cget("text") == "Calibrate pos 1"
                and sep.pos_buttons["pos2"].cget("text") == "Stop pos 2",
                f"{sep.pos_buttons['pos1'].cget('text')!r} / "
                f"{sep.pos_buttons['pos2'].cget('text')!r}",
            )
            for corner in CUBE:
                feed(
                    sep_engine,
                    "pawprint-1",
                    50 + corner[0],
                    50 + corner[1],
                    50 + corner[2],
                )
                feed(
                    sep_engine,
                    "pawprint-2",
                    150 + corner[0],
                    150 + corner[1],
                    150 + corner[2],
                )
                sep.refresh()
            sep._stop_calibration()

            clouds = sep.ranges()
            check("pos 2 записан", "pos2" in clouds["pawprint-1"], str(list(clouds["pawprint-1"])))
            check(
                "облако pos 1 не перезаписано",
                clouds["pawprint-1"]["pos1"][:2] == pos1_first,
                f"{clouds['pawprint-1']['pos1'][:2]} != {pos1_first}",
            )
            feed(sep_engine, "pawprint-1", 50, 50, 50)
            feed(sep_engine, "pawprint-2", 150, 150, 150)
            sep.refresh()
            check("pos 2: два внутри -20", sep.distance("pos2") == -20.0, str(sep.distance("pos2")))
            check(
                "pos 2 подпись",
                sep.pos2_label.cget("text") == "pos 2 distance: -20.0",
                sep.pos2_label.cget("text"),
            )
        finally:
            sep_window.close()

        print("8) Без калибровки — None и прочерк")
        fresh_engine = FakeEngine()
        fresh_engine.pawprints = {"pawprint-1": FakePaw(1)}
        fresh_window = ModuleWindow(fresh_engine, "fresh", (520, 420))
        fresh_window.withdraw()
        try:
            fresh = fresh_window.paw_hull_calibrator()
            feed(fresh_engine, "pawprint-1", 0, 0, 0)
            fresh.refresh()
            check(
                "distances = None",
                fresh.distances() == {"pos1": None, "pos2": None},
                str(fresh.distances()),
            )
            check(
                "обе подписи — прочерк",
                fresh.pos1_label.cget("text") == "pos 1 distance: –"
                and fresh.pos2_label.cget("text") == "pos 2 distance: –",
                f"{fresh.pos1_label.cget('text')!r} / {fresh.pos2_label.cget('text')!r}",
            )
            check("ranges пуст", fresh.ranges() == {}, str(fresh.ranges()))
            check("оболочек нет", fresh._hulls == {}, str(fresh._hulls))
            check("неизвестная позиция — None", fresh.distance("pos9") is None)

            record_cube(fresh, fresh_engine, "pos1", {"pawprint-1": (0.0, 0.0, 0.0)})
            feed(fresh_engine, "pawprint-1", 0, 0, 0)
            fresh.refresh()
            check("pos 1 после калибровки", fresh.distance("pos1") == -10.0, str(fresh.distance("pos1")))
            check("pos 2 всё ещё None", fresh.distance("pos2") is None, str(fresh.distance("pos2")))
            check(
                "pos 2 всё ещё прочерк",
                fresh.pos2_label.cget("text") == "pos 2 distance: –",
                fresh.pos2_label.cget("text"),
            )

            print("9) Новое устройство подхватывается refresh")
            fresh_engine.pawprints["pawprint-2"] = FakePaw(2)
            fresh.refresh()
            check("две строки", len(fresh._rows) == 2, str(list(fresh._rows)))
            check(
                "холст нового устройства",
                set(fresh.canvases) == {"pawprint-1", "pawprint-2"},
                str(list(fresh.canvases)),
            )
            check(
                "новое устройство включено",
                "pawprint-2" in fresh.included_keys(),
                str(fresh.included_keys()),
            )
            check(
                "кнопок по-прежнему две",
                len(buttons(fresh)) == 2,
                str([b.cget("text") for b in buttons(fresh)]),
            )
            fresh_engine.pawprints.pop("pawprint-2")
            fresh.refresh()
            check("отключённое устройство убрано", len(fresh._rows) == 1, str(list(fresh._rows)))
            check(
                "холст отключённого устройства убран",
                set(fresh.canvases) == {"pawprint-1"},
                str(list(fresh.canvases)),
            )
            fresh_engine.pawprints.clear()
            fresh.refresh()
            check(
                "без устройств — подсказка вместо холстов",
                fresh._empty_label is not None and not fresh.canvases,
                f"{fresh._empty_label} / {list(fresh.canvases)}",
            )
        finally:
            fresh_window.close()

        print("10) Фабрика группы и on_change")
        group = window.group("Group")
        changes: list[bool] = []
        grouped = group.paw_hull_calibrator(on_change=lambda: changes.append(True))
        check("фабрика группы", isinstance(grouped, HullCalibrator))
        check("engine и там", grouped.engine is engine)
        grouped.set_included("pawprint-1", False)
        check("on_change вызван", changes == [True], str(changes))

        print("11) Showcase-модуль hull_calibrator_demo")
        source = DEMO.read_text(encoding="utf-8")
        namespace = sandbox.build_namespace(DEMO, source)
        demo = sandbox.find_module(namespace, DEMO)
        check("класс найден", type(demo).__name__ == "HullCalibratorDemo", type(demo).__name__)

        demo_engine = FakeEngine()
        demo_engine.pawprints = {"pawprint-1": FakePaw(1)}
        app = ModuleApp(demo_engine)
        demo.init(app)
        try:
            check("окно Hull calibrator", demo.window.title() == "Hull calibrator", demo.window.title())
            check(
                "инструкция на месте",
                demo.instruction.cget("text")
                == (
                    "Click Calibrate pos 1, sweep every included PawPrint through "
                    "position 1, then click Stop pos 1; repeat for pos 2."
                ),
                demo.instruction.cget("text"),
            )
            check("виджет в окне", isinstance(demo.calibrator, HullCalibrator))
            check(
                "статус без калибровки",
                demo.status.cget("text") == "pos 1 distance: –    pos 2 distance: –",
                demo.status.cget("text"),
            )
            demo._refresh_status()
            check(
                "таймер статуса не падает",
                demo.status.cget("text").startswith("pos 1 distance:"),
                demo.status.cget("text"),
            )
            demo.tick(app, 16.0)
            check("tick не падает", True)
        finally:
            demo.shutdown(app)
            check(
                "shutdown залогирован",
                any("hull_calibrator_demo stopped" in line for line in demo_engine.logs),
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
