"""Проверка HWL: загрузка, кадры B0, сканирование, play_hwl и модуль-плеер.

Запуск:  python tools/smoke_hwl.py
"""

from __future__ import annotations

import shutil
import struct
import sys
import tkinter as tk
import warnings
from pathlib import Path
from types import SimpleNamespace

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

from engine import ModuleApp, Waveform  # noqa: E402
from engine import hwl, sandbox  # noqa: E402
from ui.main_window import apply_dark_theme  # noqa: E402
from ui.module_ui import FileTree, ModuleWindow  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


def row_texts(row) -> list[str]:
    """Text labels of a FileTree row, for the tree widget checks."""
    texts: list[str] = []
    for child in row.winfo_children():
        try:
            texts.append(str(child.cget("text")))
        except tk.TclError:
            pass
    return texts


def write_hwl(path: Path, records, extra: bytes = b"", header: bytes = hwl.HEADER) -> None:
    body = b"".join(struct.pack("<4f", *record) for record in records)
    path.write_bytes(header + body + extra)


# --------------------------------------------------------------------- заглушки
class FakeCoyote:
    """Only the ambient layer is needed by ModuleApp.play_hwl."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def play_ambient(self, waveform, channel="A", loop=True) -> None:
        self.calls.append((waveform, channel, loop))


class FakeEngine:
    def __init__(self, coyote=None) -> None:
        self.coyote = coyote
        self.logs: list[str] = []

    def log(self, message: str) -> None:
        self.logs.append(message)


class FakeLabel:
    def __init__(self, text: str = "") -> None:
        self.text = text

    def configure(self, **kwargs) -> None:
        for key, value in kwargs.items():
            setattr(self, key, value)

    def cget(self, key):
        return getattr(self, key, "")


class FakeProgress:
    def __init__(
        self,
        length: int = 400,
        maximum: float = 100,
        on_seek=None,
        on_seek_done=None,
    ) -> None:
        self.length = length
        self.maximum = maximum
        self.value = 0
        self._fraction = 0.0
        self.on_seek = on_seek
        self.on_seek_done = on_seek_done

    def configure(self, **kwargs) -> None:
        for key, value in kwargs.items():
            setattr(self, key, value)
            if key == "value":
                try:
                    self._fraction = float(value) / float(self.maximum or 100)
                except (TypeError, ValueError, ZeroDivisionError):
                    pass

    def cget(self, key):
        return getattr(self, key, "")

    @property
    def fraction(self) -> float:
        return max(0.0, min(1.0, self._fraction))

    def set(self, value: float) -> None:
        self.configure(value=max(0.0, min(100.0, float(value))))

    def seek(self, fraction: float) -> None:
        """Simulate a click/drag on the real seekable progressbar."""
        self._fraction = max(0.0, min(1.0, float(fraction)))
        self.value = self._fraction * float(self.maximum or 100)
        if self.on_seek is not None:
            self.on_seek(self._fraction)

    def release(self, fraction: float) -> None:
        self.seek(fraction)
        if self.on_seek_done is not None:
            self.on_seek_done(self.fraction)


class FakeButton:
    def __init__(self, text: str = "", on_click=None, **_kwargs) -> None:
        self.text = text
        self.on_click = on_click
        self.button = self

    def configure(self, **kwargs) -> None:
        for key, value in kwargs.items():
            setattr(self, key, value)

    def cget(self, key):
        return getattr(self, key, "")

    def invoke(self) -> None:
        if self.on_click is not None:
            self.on_click()


class FakeScroll:
    def __init__(self) -> None:
        self.widgets: list = []
        self.buttons: list[FakeButton] = []

    def button(self, text: str, **kwargs) -> FakeButton:
        widget = FakeButton(text, **kwargs)
        self.widgets.append(widget)
        self.buttons.append(widget)
        return widget

    def label(self, text: str) -> FakeLabel:
        widget = FakeLabel(text)
        self.widgets.append(widget)
        return widget

    def clear(self) -> None:
        self.widgets.clear()
        self.buttons.clear()


class FakeGroup:
    def __init__(self, compact: bool = False) -> None:
        self.widgets: list = []
        self.layout_mode = "column"
        self.compact = compact

    def layout(self, mode: str = "column") -> None:
        self.layout_mode = mode

    def group(
        self, caption: str = "", layout: str = "column", compact: bool = False
    ) -> "FakeGroup":
        widget = FakeGroup(compact)
        widget.layout(layout)
        self.widgets.append(widget)
        return widget

    def button(self, text: str, **kwargs) -> FakeButton:
        widget = FakeButton(text, **kwargs)
        self.widgets.append(widget)
        return widget

    def progress(
        self,
        length: int = 400,
        maximum: float = 100,
        on_seek=None,
        on_seek_done=None,
    ) -> FakeProgress:
        widget = FakeProgress(length, maximum, on_seek, on_seek_done)
        self.widgets.append(widget)
        return widget

    def label(self, text: str, **kwargs) -> FakeLabel:
        widget = FakeLabel(text)
        widget.configure(**kwargs)
        self.widgets.append(widget)
        return widget

    def file_tree(self, tree, on_file=None) -> "FakeFileTree":
        widget = FakeFileTree(tree, on_file)
        self.widgets.append(widget)
        return widget


class FakeFileTree:
    """Stand-in for ``ui.module_ui.FileTree`` in the fake window."""

    def __init__(self, tree, on_file=None) -> None:
        self.data = tree
        self.on_file = on_file

    def activate(self, path) -> None:
        if self.on_file is not None:
            self.on_file(path)


class FakeWindow(FakeGroup):
    def __init__(self, title: str = "", size: tuple[int, int] = (0, 0)) -> None:
        super().__init__()
        self.title = title
        self.size = size
        self.layout_mode = "grid"
        self.row_weights: dict[object, int] = {}

    def scroll(self, height: int = 280) -> FakeScroll:
        widget = FakeScroll()
        self.widgets.append(widget)
        return widget

    def add_row(self, widget, weight: int = 0):
        """Mirror ModuleWindow.add_row for the layout assertions."""
        if widget not in self.widgets:
            self.widgets.append(widget)
        self.row_weights[widget] = max(0, int(weight))
        return widget


class FakeApp:
    """The part of ModuleApp that the showcase player uses."""

    def __init__(self, files=(), coyote=None) -> None:
        self.files = [Path(path) for path in files]
        self.coyote = coyote
        self.logs: list[str] = []
        self.windows: list[FakeWindow] = []
        self.queue: list[tuple] = []
        self.appended: list[tuple] = []

    def window(self, title: str = "", size: tuple[int, int] = (360, 360)) -> FakeWindow:
        widget = FakeWindow(title, size)
        self.windows.append(widget)
        return widget

    def hwl_files(self) -> list[Path]:
        return list(self.files)

    def hwl_tree(self, folder=None) -> list[dict]:
        self.tree_folder = folder
        if not self.files:
            return []
        return [
            {"name": path.name, "path": str(path), "is_dir": False}
            for path in self.files
        ]

    def load_hwl(self, path):
        try:
            return hwl.load(Path(path))
        except (OSError, ValueError):
            return None

    def hwl_frame(self, data, index: int, side: str = "left", *, amp_scale: float = 1.0):
        if data is None or index < 0 or index >= data.frame_count:
            return None
        return hwl.frame_values(data, index, side, amp_scale=amp_scale)

    def append_waveform(self, freqs, ints, channel: str = "A") -> bool:
        frame = (tuple(freqs), tuple(ints), channel)
        self.appended.append(frame)
        self.queue.append(frame)
        return True

    def pending_frames(self, channel: str = "A") -> int:
        return sum(1 for frame in self.queue if frame[2] == channel)

    def clear_waveform(self, channel: str = "A") -> None:
        self.queue = [frame for frame in self.queue if frame[2] != channel]

    def log(self, message: str) -> None:
        self.logs.append(message)


def module_class():
    path = ROOT / "user_logic" / "hwl_player.py"
    namespace = sandbox.build_namespace(path, path.read_text(encoding="utf-8"))
    return path, sandbox.find_module(namespace, path)


# ---------------------------------------------------------------------- проверки
def main() -> int:
    temp_files: list[Path] = []
    scan_dir = ROOT / ".tmp_hwl_scan"
    tree_dir = ROOT / ".tmp_hwl_tree"

    try:
        main_file = ROOT / ".tmp_hwl_smoke.hwl"
        trunc_file = ROOT / ".tmp_hwl_trunc.hwl"
        bad_file = ROOT / ".tmp_hwl_bad.hwl"
        short_file = ROOT / ".tmp_hwl_short.hwl"
        empty_file = ROOT / ".tmp_hwl_empty.hwl"
        clamp_file = ROOT / ".tmp_hwl_clamp.hwl"
        fields_file = ROOT / ".tmp_hwl_fields.hwl"
        play_file = ROOT / ".tmp_hwl_play.hwl"
        second_file = ROOT / ".tmp_hwl_second.hwl"
        stereo_file = ROOT / ".tmp_hwl_stereo.hwl"
        seek_file = ROOT / ".tmp_hwl_seek.hwl"
        temp_files.extend(
            [
                main_file,
                trunc_file,
                bad_file,
                short_file,
                empty_file,
                clamp_file,
                fields_file,
                play_file,
                second_file,
                stereo_file,
                seek_file,
            ]
        )

        # 5 pulses: two frames, the last one padded with silence.
        main_records = [
            (1.0, 1.0, 0.0, 0.0),
            (0.5, 0.5, 1.0, 1.0),
            (0.0, 0.0, 0.0, 0.0),
            (0.25, 0.25, 0.5, 0.5),
            (0.75, 0.75, 0.5, 0.5),
        ]
        write_hwl(main_file, main_records)
        write_hwl(trunc_file, [main_records[0]], extra=b"abc")
        write_hwl(bad_file, [main_records[0]], header=b"NOOOOOO!")
        short_file.write_bytes(b"YEAH")
        write_hwl(empty_file, [])
        write_hwl(clamp_file, [(1.5, -0.2, 2.0, -1.0)])
        write_hwl(fields_file, [(0.25, 0.5, 0.75, 1.0)])
        write_hwl(play_file, main_records)
        write_hwl(second_file, [(0.5, 0.5, 0.5, 0.5)] * 12)
        # 400 pulses = 100 frames = 10 s: long enough to see seeks in the clock.
        write_hwl(seek_file, [(0.5, 0.5, 0.5, 0.5)] * 400)
        write_hwl(stereo_file, [(0.2, 0.8, 0.2, 0.8)] * 5)

        print("1) Загрузка HWL и заголовок")
        data = hwl.load(main_file)
        check("файл загружен", isinstance(data, hwl.Hwl))
        check("5 импульсов", len(data.pulses) == 5, str(len(data.pulses)))
        check("длительность 0.125 с", abs(data.duration_s - 0.125) < 1e-9, str(data.duration_s))
        check("частота пульсов 40", data.pulse_rate == 40, str(data.pulse_rate))
        check("имя без расширения", data.name == main_file.stem, data.name)
        check("2 кадра на 5 импульсов", data.frame_count == 2, str(data.frame_count))

        fields = hwl.load(fields_file)
        check(
            "порядок left_amp/right_amp/left_freq/right_freq",
            fields.pulses[0] == (0.25, 0.5, 0.75, 1.0),
            str(fields.pulses[0]),
        )
        clamped = hwl.load(clamp_file)
        check(
            "значения зажимаются в 0..1",
            clamped.pulses[0] == (1.0, 0.0, 1.0, 0.0),
            str(clamped.pulses[0]),
        )

        try:
            hwl.load(bad_file)
            check("плохой заголовок отклонён", False)
        except ValueError as error:
            check("плохой заголовок отклонён", "YEAHBOI!" in str(error), str(error))
        try:
            hwl.load(short_file)
            check("короткий файл отклонён", False)
        except ValueError:
            check("короткий файл отклонён", True)

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            truncated = hwl.load(trunc_file)
        check("хвостовой огрызок игнорируется", len(truncated.pulses) == 1, str(len(truncated.pulses)))
        check(
            "о хвосте предупреждают",
            any(issubclass(item.category, RuntimeWarning) for item in caught),
            str([item.category.__name__ for item in caught]),
        )

        print("2) Четыре пульса = один кадр B0")
        freqs, ints = hwl.frame_values(data, 0)
        check("первый кадр: 4 пульса", freqs == (100, 10, 100, 18), str(freqs))
        check("первый кадр: интенсивности", ints == (100, 50, 0, 25), str(ints))
        freqs, ints = hwl.frame_values(data, 1)
        check("последний кадр добит тишиной", freqs == (18, 10, 10, 10), str(freqs))
        check("тишина: интенсивность 0", ints == (75, 0, 0, 0), str(ints))

        print("2b) Стерео: левая и правая стороны дают разные данные")
        stereo = hwl.load(stereo_file)
        left_freqs, left_ints = hwl.frame_values(stereo, 0, side="left")
        right_freqs, right_ints = hwl.frame_values(stereo, 0, side="right")
        check("левый канал: амплитуда 0.2 -> 20", left_ints == (20, 20, 20, 20), str(left_ints))
        check("правый канал: амплитуда 0.8 -> 80", right_ints == (80, 80, 80, 80), str(right_ints))
        check(
            "частота правого канала из right_freq",
            right_freqs == (hwl.freq_code(0.8),) * 4,
            str(right_freqs),
        )
        check(
            "частота левого канала из left_freq",
            left_freqs == (hwl.freq_code(0.2),) * 4,
            str(left_freqs),
        )
        check("частоты сторон различаются", left_freqs != right_freqs, str((left_freqs, right_freqs)))
        check("стороны дают разные кадры", (left_freqs, left_ints) != (right_freqs, right_ints))
        check(
            "left по умолчанию",
            hwl.frame_values(stereo, 0) == (left_freqs, left_ints),
            str(hwl.frame_values(stereo, 0)),
        )
        try:
            hwl.frame_values(stereo, 0, side="center")
            check("неизвестная сторона отклонена", False)
        except ValueError:
            check("неизвестная сторона отклонена", True)

        left_wave = hwl.to_waveform(stereo, side="left")
        right_wave = hwl.to_waveform(stereo, side="right")
        check("to_waveform слева: левые значения", left_wave.frames[0].ints == left_ints)
        check(
            "to_waveform справа: правые значения",
            right_wave.frames[0].ints == right_ints
            and right_wave.frames[0].freqs == right_freqs,
            str(right_wave.frames[0]),
        )
        check(
            "to_waveform справа отличается от левой",
            right_wave.frames[0] != left_wave.frames[0],
        )
        check(
            "to_waveform без side — левая",
            hwl.to_waveform(stereo).frames[0] == left_wave.frames[0],
        )

        print("3) Формула периода и интенсивности")
        check("v=0 -> 10 Гц -> период 100", hwl.freq_code(0.0) == 100, str(hwl.freq_code(0.0)))
        check("v=1 -> 100 Гц -> период 10", hwl.freq_code(1.0) == 10, str(hwl.freq_code(1.0)))
        check(
            "1000 Гц? нет: 1 Гц -> период 1000 -> 240",
            hwl.freq_code(0.0, (1, 10)) == 240,
            str(hwl.freq_code(0.0, (1, 10))),
        )
        check(
            "период 200 мс сжимается в 120",
            hwl.freq_code(4 / 9, (1, 10)) == 120,
            str(hwl.freq_code(4 / 9, (1, 10))),
        )
        check("amp v=0 -> 0", hwl.intensity(0.0) == 0, str(hwl.intensity(0.0)))
        check("amp v=1 -> 100", hwl.intensity(1.0) == 100, str(hwl.intensity(1.0)))
        check("amp v=0.25 -> 25", hwl.intensity(0.25) == 25, str(hwl.intensity(0.25)))
        check("amp_scale=2 зажимается", hwl.intensity(0.75, 2.0) == 100, str(hwl.intensity(0.75, 2.0)))
        check("amp_scale=0.5", hwl.intensity(1.0, 0.5) == 50, str(hwl.intensity(1.0, 0.5)))

        values = [0.0, 0.05, 0.12, 0.3, 0.55, 0.8, 0.95, 1.0]
        range_file = ROOT / ".tmp_hwl_range.hwl"
        temp_files.append(range_file)
        write_hwl(
            range_file,
            [(value, 1.0 - value, value, 1.0 - value) for value in values],
        )
        wide = hwl.to_waveform(hwl.load(range_file), channel_freq=(1, 10), amp_scale=0.5)
        all_freqs = [freq for frame in wide.frames for freq in frame.freqs]
        all_ints = [level for frame in wide.frames for level in frame.ints]
        check(
            "периоды всегда 10..240",
            all(hwl.MIN_FREQ_CODE <= freq <= hwl.MAX_FREQ_CODE for freq in all_freqs),
            str(all_freqs),
        )
        check(
            "интенсивности всегда 0..100",
            all(0 <= level <= 100 for level in all_ints),
            str(all_ints),
        )
        check("amp_scale применён", max(all_ints) <= 50, str(max(all_ints)))

        print("4) to_waveform и сканирование")
        waveform = hwl.to_waveform(data)
        check("Waveform из HWL", isinstance(waveform, Waveform))
        check("2 кадра", len(waveform) == 2, str(len(waveform)))
        check("имя из HWL", waveform.name == data.name, waveform.name)
        check("без цикла по умолчанию", waveform.loop is False)
        check("цикл передаётся", hwl.to_waveform(data, loop=True).loop is True)
        check(
            "кадры совпадают с frame_values",
            waveform.frames[1].freqs == hwl.frame_values(data, 1)[0],
            str(waveform.frames[1].freqs),
        )
        try:
            hwl.to_waveform(hwl.load(empty_file))
            check("пустой HWL не даёт волну", False)
        except ValueError:
            check("пустой HWL не даёт волну", True)

        scan_dir.mkdir(exist_ok=True)
        (scan_dir / "b.hwl").write_bytes(hwl.HEADER)
        (scan_dir / "A.HWL").write_bytes(hwl.HEADER)
        (scan_dir / "note.txt").write_text("not a wave", encoding="utf-8")
        found = hwl.scan(scan_dir)
        check("найдено 2 файла", len(found) == 2, str([path.name for path in found]))
        check(
            "сортировка без учёта регистра",
            [path.name for path in found] == ["A.HWL", "b.hwl"],
            str([path.name for path in found]),
        )
        check("отсутствующая папка -> пусто", hwl.scan(ROOT / ".tmp_hwl_no_folder") == [])

        print("5) ModuleApp.play_hwl — стерео на A и B")
        engine = FakeEngine(FakeCoyote())
        app = ModuleApp(engine)
        check(
            "hwl_frame по умолчанию — левая сторона",
            app.hwl_frame(stereo, 0) == (left_freqs, left_ints),
            str(app.hwl_frame(stereo, 0)),
        )
        check(
            "hwl_frame side=right",
            app.hwl_frame(stereo_file.name, 0, side="right") == (right_freqs, right_ints),
            str(app.hwl_frame(stereo_file.name, 0, side="right")),
        )
        check("hwl_frame вне диапазона -> None", app.hwl_frame(stereo, 99) is None)
        check(
            "относительный путь играет",
            app.play_hwl(stereo_file.name, loop=False) is True,
            str(engine.logs[-1:]),
        )
        check("два вызова play_ambient", len(engine.coyote.calls) == 2, str(engine.coyote.calls))
        left_ambient, left_channel, left_loop = engine.coyote.calls[0]
        right_ambient, right_channel, right_loop = engine.coyote.calls[1]
        check("ambient получил Waveform", isinstance(left_ambient, Waveform) and isinstance(right_ambient, Waveform))
        check("левый канал на A", left_channel == "A", str(left_channel))
        check("правый канал на B", right_channel == "B", str(right_channel))
        check("loop=False передан обоим", left_loop is False and right_loop is False)
        check("2 кадра в каждой волне", len(left_ambient) == 2 and len(right_ambient) == 2, str((len(left_ambient), len(right_ambient))))
        check("левая волна — левые амплитуды", left_ambient.frames[0].ints == (20, 20, 20, 20), str(left_ambient.frames[0].ints))
        check("правая волна — правые амплитуды", right_ambient.frames[0].ints == (80, 80, 80, 80), str(right_ambient.frames[0].ints))
        check("левая и правая волны различаются", left_ambient.frames != right_ambient.frames)

        single_engine = FakeEngine(FakeCoyote())
        check(
            "both=False играет",
            ModuleApp(single_engine).play_hwl(stereo_file.name, both=False) is True,
        )
        check("both=False: один вызов", len(single_engine.coyote.calls) == 1, str(single_engine.coyote.calls))
        single_wave, single_channel, _single_loop = single_engine.coyote.calls[0]
        check("both=False: канал A", single_channel == "A", str(single_channel))
        check("both=False: левая сторона", single_wave.frames[0].ints == (20, 20, 20, 20), str(single_wave.frames[0].ints))

        check("нет файла -> False", app.play_hwl("no_such_file.hwl") is False)
        check("ошибка в логе", any("hwl" in line for line in engine.logs), str(engine.logs[-1:]))
        check("плохой файл -> False", app.play_hwl(bad_file.name) is False)
        check("пустой HWL -> False", app.play_hwl(empty_file.name) is False)

        scaled_engine = FakeEngine(FakeCoyote())
        ModuleApp(scaled_engine).play_hwl(stereo_file.name, amp_scale=0.5)
        scaled_left, scaled_right = (call[0] for call in scaled_engine.coyote.calls)
        check(
            "amp_scale в обеих волнах",
            scaled_left.frames[0].ints == (10, 10, 10, 10)
            and scaled_right.frames[0].ints == (40, 40, 40, 40),
            str((scaled_left.frames[0].ints, scaled_right.frames[0].ints)),
        )

        no_coyote = FakeEngine(None)
        check("без Coyote -> False", ModuleApp(no_coyote).play_hwl(stereo_file.name) is False)

        print("6) Демо-модуль в песочнице")
        module_path, module = module_class()
        check("класс найден", type(module).__name__ == "HwlPlayer", type(module).__name__)

        demo = FakeApp([main_file, second_file], coyote=SimpleNamespace(connected=True))
        module.init(demo)
        check("окно 720x560", demo.windows[0].size == (720, 560), str(demo.windows[0].size))
        check("заголовок окна", demo.windows[0].title == "HWL player", demo.windows[0].title)
        check("раскладка column", demo.windows[0].layout_mode == "column", demo.windows[0].layout_mode)
        board = module.board
        check("кнопка на каждый файл", len(board.buttons) == 2, str(len(board.buttons)))
        check("первый файл выбран", module.selected == main_file, str(module.selected))
        check("подпись файла", module.filename.cget("text") == main_file.name, module.filename.cget("text"))
        check("кадров у первого файла", module.total_frames == 2, str(module.total_frames))
        check(
            "активная кнопка помечена",
            board.buttons[0].cget("text").startswith("●")
            and board.buttons[1].cget("text").startswith("○"),
            ascii([button.cget("text") for button in board.buttons]),
        )

        board.buttons[1].invoke()
        check("клик выбрал второй файл", module.selected == second_file, str(module.selected))
        check("подпись обновилась", module.filename.cget("text") == second_file.name, module.filename.cget("text"))
        check("кадров у второго файла", module.total_frames == 3, str(module.total_frames))
        check(
            "активный маркер переехал",
            board.buttons[1].cget("text").startswith("●")
            and board.buttons[0].cget("text").startswith("○"),
            ascii([button.cget("text") for button in board.buttons]),
        )

        module._on_play()
        check("Play запускает", module.playing is True)
        for _ in range(20):
            module.tick(demo, 20.0)
            demo.queue.clear()  # pretend the B0 loop played the queued frames
        check("воспроизведение закончилось", module.playing is False)
        check("прогресс 100%", float(module.progress.value) == 100.0, str(module.progress.value))
        check("очередь очищена", demo.queue == [], str(demo.queue))
        check("статус finished", module.status.cget("text") == "finished", module.status.cget("text"))
        check("кадров отправлено (оба канала)", len(demo.appended) == 6, str(len(demo.appended)))
        check(
            "каналы чередуются A/B",
            [frame[2] for frame in demo.appended] == ["A", "B", "A", "B", "A", "B"],
            str([frame[2] for frame in demo.appended]),
        )
        expected = ((18, 18, 18, 18), (50, 50, 50, 50))
        check(
            "кадры по формуле HWL",
            all(frame[:2] == expected for frame in demo.appended),
            str(demo.appended[:1]),
        )

        module._on_play()
        module._on_stop()
        check("Stop останавливает", module.playing is False)
        check("Stop сбрасывает прогресс", float(module.progress.value) == 0.0, str(module.progress.value))
        check("Stop чистит очередь", demo.queue == [])
        check("часы сброшены", module.current.cget("text").startswith("current: 0:00 / 0:00"), module.current.cget("text"))

        print("6b) Нет Coyote — кадры не уходят")
        lonely = FakeApp([main_file], coyote=None)
        lonely_module = type(module)()
        lonely_module.init(lonely)
        lonely_module._on_play()
        check("Play без Coyote помечен", lonely_module.status.cget("text") == "not connected", lonely_module.status.cget("text"))
        for _ in range(5):
            lonely_module.tick(lonely, 20.0)
        check("кадров нет", lonely.appended == [], str(lonely.appended))
        check("статус not connected", lonely_module.status.cget("text") == "not connected", lonely_module.status.cget("text"))
        lonely_module._on_stop()

        print("6c) Ограничение в 400 кнопок")
        many_files = [main_file] + [ROOT / f".tmp_hwl_fake_{index}.hwl" for index in range(400)]
        many = FakeApp(many_files, coyote=SimpleNamespace(connected=True))
        many_module = type(module)()
        many_module.init(many)
        check("не больше 400 кнопок", len(many_module.board.buttons) == 400, str(len(many_module.board.buttons)))
        hint = many_module.board.widgets[-1]
        check(
            "подсказка об усечении",
            "400" in hint.cget("text") and "401" in hint.cget("text"),
            hint.cget("text"),
        )
        many_module.shutdown(many)

        print("6d) Перемотка HWL player: раскладка, seek, пауза")
        player_window = demo.windows[0]
        player_header = player_window.widgets[0]
        check(
            "шапка плеера weight 0",
            player_window.row_weights.get(player_header) == 0,
            str(player_window.row_weights),
        )
        check(
            "доска плеера weight 1",
            player_window.row_weights.get(module.board) == 1,
            str(player_window.row_weights),
        )

        seek_app = FakeApp([seek_file], coyote=SimpleNamespace(connected=True))
        seek_module = type(module)()
        seek_module.init(seek_app)
        check(
            "on_seek проброшен",
            seek_module.progress.on_seek is not None,
            str(seek_module.progress.on_seek),
        )
        seek_module._on_play()
        seek_app.queue.append(((10, 10, 10, 10), (0, 0, 0, 0), "A"))
        seek_app.queue.append(((10, 10, 10, 10), (0, 0, 0, 0), "B"))
        seek_module.progress.seek(0.5)
        check("seek 50%: индекс", seek_module.index == 50, str(seek_module.index))
        check("seek 50%: очереди очищены", seek_app.queue == [], str(seek_app.queue))
        check("seek 50%: не остановил play", seek_module.playing is True)
        check(
            "seek 50%: часы",
            seek_module.current.cget("text") == "current: 0:05 / 0:10",
            seek_module.current.cget("text"),
        )
        check(
            "seek 50%: прогресс",
            abs(float(seek_module.progress.value) - 50.0) < 1e-6,
            str(seek_module.progress.value),
        )
        before_seek_tick = len(seek_app.appended)
        seek_module.tick(seek_app, 20.0)
        check(
            "seek 50%: играет дальше",
            seek_module.playing is True
            and len(seek_app.appended) > before_seek_tick
            and seek_module.index > 50,
            str((seek_module.playing, seek_module.index)),
        )

        seek_module._on_stop()
        seek_module.progress.seek(0.25)
        check(
            "seek на паузе: индекс",
            seek_module.playing is False and seek_module.index == 25,
            str((seek_module.playing, seek_module.index)),
        )
        check("seek на паузе: статус", seek_module.status.cget("text") == "paused", seek_module.status.cget("text"))
        check(
            "seek на паузе: часы",
            seek_module.current.cget("text") == "current: 0:02 / 0:10",
            seek_module.current.cget("text"),
        )
        check(
            "seek на паузе: прогресс",
            abs(float(seek_module.progress.value) - 25.0) < 1e-6,
            str(seek_module.progress.value),
        )
        seek_module.progress.seek(1.0)
        check(
            "seek зажимается к концу",
            seek_module.index == seek_module.total_frames,
            str(seek_module.index),
        )
        seek_module.shutdown(seek_app)

        print("7) Виджеты окна: progressbar и прокрутка")
        root = tk.Tk()
        root.withdraw()
        apply_dark_theme(root)
        window = ModuleWindow(SimpleNamespace(), "hwl widgets", (520, 420))
        window.withdraw()
        try:
            window.layout("column")
            bar = window.progress(length=400, maximum=100)
            board_widget = window.scroll(height=200)
            inner = window.group("outer").group("inner")
            inner_button = board_widget.button("file", on_click=lambda: None)
            compact_button = window.button("Go", width=4, compact=True)
            compact_group = window.group("", layout="row", compact=True)
            compact_group.button("Play", width=4, compact=True)
            compact_group.progress(
                length=120, maximum=100, on_seek=lambda _fraction: None
            )
            check(
                "compact button width",
                int(compact_button.button.cget("width")) == 4,
                str(compact_button.button.cget("width")),
            )
            check(
                "compact button style",
                "Compact" in str(compact_button.button.cget("style")),
                str(compact_button.button.cget("style")),
            )
            check("compact group", compact_group._compact is True)
            check("progressbar length 400", int(bar.cget("length")) == 400, str(bar.cget("length")))
            check("progressbar determinate", str(bar.cget("mode")) == "determinate", str(bar.cget("mode")))
            check("вложенная группа", type(inner).__name__ == "ModuleGroup", type(inner).__name__)
            check("canvas внутри scroll", isinstance(board_widget.canvas, tk.Canvas))
            check(
                "вертикальный scrollbar",
                str(board_widget.scrollbar.cget("orient")) == "vertical",
                str(board_widget.scrollbar.cget("orient")),
            )
            check("кнопка во внутреннем фрейме", inner_button.master is board_widget.inner)
            check("колесо мыши привязано", bool(board_widget.canvas.bind("<MouseWheel>")))
            check(
                "scrollbar связан с canvas",
                str(board_widget.canvas.cget("yscrollcommand")) != "",
                str(board_widget.canvas.cget("yscrollcommand")),
            )

            print("7a) Перемотка прогрессбара мышью")
            bar.set(50)
            check(
                "set(50) ставит половину",
                abs(float(bar.cget("value")) - 50.0) < 1e-6
                and abs(bar.fraction - 0.5) < 1e-6,
                str((bar.cget("value"), bar.fraction)),
            )
            bar.configure(value=0)

            seeks: list[float] = []
            seek_dones: list[float] = []
            seek_bar = window.progress(
                length=200,
                maximum=100,
                on_seek=seeks.append,
                on_seek_done=seek_dones.append,
            )
            window.update()
            seek_width = seek_bar.winfo_width()
            if seek_width <= 1:
                seek_width = int(float(seek_bar.cget("length")))
            seek_bar.event_generate("<Button-1>", x=int(seek_width * 0.25))
            window.update()
            check(
                "клик на 25% зовёт on_seek",
                bool(seeks) and abs(seeks[-1] - 0.25) < 0.02,
                str(seeks),
            )
            check(
                "клик на 25% двигает значение",
                abs(float(seek_bar.cget("value")) - 25.0) < 2.0,
                str(seek_bar.cget("value")),
            )
            check(
                "fraction после клика",
                abs(seek_bar.fraction - 0.25) < 0.02,
                str(seek_bar.fraction),
            )

            seek_bar.event_generate("<B1-Motion>", x=int(seek_width * 0.75))
            window.update()
            check(
                "перетаскивание на 75%",
                len(seeks) >= 2 and abs(seeks[-1] - 0.75) < 0.02,
                str(seeks),
            )
            check(
                "значение следует за мышью",
                abs(float(seek_bar.cget("value")) - 75.0) < 2.0,
                str(seek_bar.cget("value")),
            )

            seek_bar.event_generate("<ButtonRelease-1>", x=int(seek_width * 0.75))
            window.update()
            check(
                "release зовёт on_seek_done",
                bool(seek_dones) and abs(seek_dones[-1] - 0.75) < 0.02,
                str(seek_dones),
            )
            seek_bar.seek(0.5)
            check(
                "программный seek(0.5)",
                abs(seek_bar.fraction - 0.5) < 1e-6
                and abs(seeks[-1] - 0.5) < 1e-6,
                str((seek_bar.fraction, seeks[-1])),
            )

            print("7a2) add_row: компактная шапка и растущее дерево")
            layout_window = ModuleWindow(SimpleNamespace(), "weights", (360, 300))
            layout_window.withdraw()
            try:
                layout_window.layout("column")
                header = layout_window.group("", compact=True)
                weight_tree = layout_window.file_tree(
                    [{"name": "a.hwl", "path": "a.hwl", "is_dir": False}]
                )
                layout_window.add_row(header, weight=0)
                layout_window.add_row(weight_tree, weight=1)
                layout_window.update_idletasks()
                check(
                    "add_row не дублирует виджет",
                    len(layout_window._widgets) == 2,
                    str(len(layout_window._widgets)),
                )
                check(
                    "шапка: weight 0",
                    int(layout_window.body.grid_rowconfigure(0, "weight")) == 0,
                    str(layout_window.body.grid_rowconfigure(0, "weight")),
                )
                check(
                    "дерево: weight 1",
                    int(layout_window.body.grid_rowconfigure(1, "weight")) == 1,
                    str(layout_window.body.grid_rowconfigure(1, "weight")),
                )
                # Tk on Windows needs one realized row before a withdrawn
                # window with a FileTree is destroyed, so click a row first.
                weight_tree.nodes()["a.hwl"].event_generate("<Button-1>")
                layout_window.update()
            finally:
                layout_window.close()

            print("7b) FileTree: корень, раскрытие, сворачивание, клик")
            clicked: list[str] = []
            file_tree_data = [
                {
                    "name": "Folder",
                    "path": "Folder",
                    "is_dir": True,
                    "children": [
                        {"name": "a.hwl", "path": "Folder/a.hwl", "is_dir": False},
                        {
                            "name": "Sub",
                            "path": "Folder/Sub",
                            "is_dir": True,
                            "children": [
                                {
                                    "name": "b.hwl",
                                    "path": "Folder/Sub/b.hwl",
                                    "is_dir": False,
                                }
                            ],
                        },
                    ],
                },
                {"name": "Root.hwl", "path": "Root.hwl", "is_dir": False},
            ]
            file_tree = window.file_tree(
                file_tree_data, on_file=lambda path: clicked.append(path)
            )
            window.update()
            check("FileTree создан", isinstance(file_tree, FileTree), type(file_tree).__name__)
            check(
                "только корневые строки",
                set(file_tree.nodes()) == {"Folder", "Root.hwl"},
                str(sorted(file_tree.nodes())),
            )
            check(
                "папка: стрелка и имя",
                row_texts(file_tree.nodes()["Folder"]) == ["▸", "Folder"],
                str(row_texts(file_tree.nodes()["Folder"])),
            )
            check(
                "файл .hwl: иконка и имя",
                row_texts(file_tree.nodes()["Root.hwl"]) == ["♪", "Root.hwl"],
                str(row_texts(file_tree.nodes()["Root.hwl"])),
            )
            check("вложенные скрыты", "Folder/a.hwl" not in file_tree.nodes())

            file_tree.nodes()["Folder"].event_generate("<Button-1>")
            window.update()
            check(
                "клик по папке раскрыл детей",
                {"Folder/a.hwl", "Folder/Sub"} <= set(file_tree.nodes()),
                str(sorted(file_tree.nodes())),
            )
            check(
                "стрелка стала ▾",
                row_texts(file_tree.nodes()["Folder"]) == ["▾", "Folder"],
                str(row_texts(file_tree.nodes()["Folder"])),
            )
            check("is_expanded", file_tree.is_expanded("Folder"))
            check(
                "вложенная папка осталась закрытой",
                "Folder/Sub/b.hwl" not in file_tree.nodes(),
            )

            file_tree.expand("Folder/Sub")
            window.update()
            check(
                "expand вложенной папки",
                "Folder/Sub/b.hwl" in file_tree.nodes(),
                str(sorted(file_tree.nodes())),
            )
            file_tree.collapse("Folder/Sub")
            window.update()
            check(
                "collapse вложенной папки",
                "Folder/Sub/b.hwl" not in file_tree.nodes(),
                str(sorted(file_tree.nodes())),
            )

            clicked.clear()
            file_tree.nodes()["Folder/a.hwl"].event_generate("<Button-1>")
            window.update()
            check("клик по файлу зовёт on_file", clicked == ["Folder/a.hwl"], str(clicked))

            file_tree.nodes()["Folder"].event_generate("<Button-1>")
            window.update()
            check(
                "повторный клик свернул папку",
                "Folder/a.hwl" not in file_tree.nodes()
                and "Folder/Sub" not in file_tree.nodes(),
                str(sorted(file_tree.nodes())),
            )
            check(
                "стрелка снова ▸",
                row_texts(file_tree.nodes()["Folder"]) == ["▸", "Folder"],
                str(row_texts(file_tree.nodes()["Folder"])),
            )

            file_tree.expand("Folder/Sub")
            window.update()
            check(
                "expand глубокого пути раскрывает предков",
                file_tree.is_expanded("Folder")
                and file_tree.is_expanded("Folder/Sub")
                and "Folder/Sub/b.hwl" in file_tree.nodes(),
                str(sorted(file_tree.nodes())),
            )
            check("колесо мыши привязано к FileTree", bool(file_tree.canvas.bind("<MouseWheel>")))
            check(
                "scrollbar FileTree вертикальный",
                str(file_tree.scrollbar.cget("orient")) == "vertical",
                str(file_tree.scrollbar.cget("orient")),
            )

            file_tree.refresh(
                [{"name": "Other.hwl", "path": "Other.hwl", "is_dir": False}]
            )
            window.update()
            check(
                "refresh заменяет дерево",
                set(file_tree.nodes()) == {"Other.hwl"},
                str(sorted(file_tree.nodes())),
            )
        finally:
            window.close()
            root.destroy()

        print("8) ModuleApp.hwl_tree: вложенные папки и файлы")
        tree_dir.mkdir(parents=True, exist_ok=True)
        for relative in (
            "Alpha/b.hwl",
            "Alpha/A.hwl",
            "beta/B.hwl",
            "beta/inner/c.hwl",
            "Root.hwl",
        ):
            target = tree_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            write_hwl(target, [(0.2, 0.8, 0.2, 0.8)])
        (tree_dir / "note.txt").write_text("not a wave", encoding="utf-8")

        tree_app = ModuleApp(FakeEngine())
        nested = tree_app.hwl_tree(tree_dir)
        check("корень: две папки и файл", len(nested) == 3, str([node["name"] for node in nested]))
        check(
            "папки раньше файлов",
            [node["is_dir"] for node in nested] == [True, True, False],
            str([node["is_dir"] for node in nested]),
        )
        check(
            "корень отсортирован без учёта регистра",
            [node["name"] for node in nested] == ["Alpha", "beta", "Root.hwl"],
            str([node["name"] for node in nested]),
        )
        alpha = nested[0]
        check(
            "Alpha: два файла по алфавиту",
            [node["name"] for node in alpha["children"]] == ["A.hwl", "b.hwl"],
            str([node["name"] for node in alpha["children"]]),
        )
        check("у файла нет children", "children" not in alpha["children"][0])
        beta = nested[1]
        check(
            "beta: папка inner раньше файла",
            [node["name"] for node in beta["children"]] == ["inner", "B.hwl"],
            str([node["name"] for node in beta["children"]]),
        )
        inner = beta["children"][0]
        check("inner — вложенная папка", inner["is_dir"] is True)
        check(
            "inner содержит c.hwl",
            [node["name"] for node in inner["children"]] == ["c.hwl"],
            str([node["name"] for node in inner["children"]]),
        )
        check(
            "пути узлов ведут на диск",
            Path(nested[2]["path"]).is_file()
            and Path(alpha["path"]).is_dir()
            and Path(inner["children"][0]["path"]).is_file(),
            str(nested[2]["path"]),
        )
        check(
            "относительная папка",
            [node["name"] for node in tree_app.hwl_tree(tree_dir.name)]
            == ["Alpha", "beta", "Root.hwl"],
            str([node["name"] for node in tree_app.hwl_tree(tree_dir.name)]),
        )
        check("несуществующая папка -> пусто", tree_app.hwl_tree(ROOT / ".tmp_hwl_no_tree") == [])
        default_tree = tree_app.hwl_tree()
        check("hwl_tree() по умолчанию не пуст", len(default_tree) > 0, str(len(default_tree)))

        print("9) Демо hwl_tree в песочнице")
        tree_module_path = ROOT / "user_logic" / "hwl_tree.py"
        tree_namespace = sandbox.build_namespace(
            tree_module_path, tree_module_path.read_text(encoding="utf-8")
        )
        tree_module = sandbox.find_module(tree_namespace, tree_module_path)
        check("класс HwlTree найден", type(tree_module).__name__ == "HwlTree", type(tree_module).__name__)

        tree_demo = FakeApp([stereo_file], coyote=SimpleNamespace(connected=True))
        tree_module.init(tree_demo)
        check(
            "окно 760x620",
            tree_demo.windows[0].size == (760, 620),
            str(tree_demo.windows[0].size),
        )
        check("заголовок HWL tree", tree_demo.windows[0].title == "HWL tree", tree_demo.windows[0].title)
        check("раскладка column", tree_demo.windows[0].layout_mode == "column", tree_demo.windows[0].layout_mode)
        check("hwl_tree() вызван без папки", tree_demo.tree_folder is None)
        check(
            "file_tree получил дерево",
            isinstance(tree_module.tree, FakeFileTree) and bool(tree_module.tree.data),
            type(tree_module.tree).__name__,
        )
        check("file_tree получил on_file", tree_module.tree.on_file is not None)
        tree_window = tree_demo.windows[0]
        tree_header = tree_window.widgets[0]
        check(
            "шапка дерева weight 0",
            tree_window.row_weights.get(tree_header) == 0,
            str(tree_window.row_weights),
        )
        check(
            "дерево weight 1",
            tree_window.row_weights.get(tree_module.tree) == 1,
            str(tree_window.row_weights),
        )

        tree_module.tree.activate(str(stereo_file))
        check("клик выбрал файл", tree_module.selected == str(stereo_file), str(tree_module.selected))
        check("клик сразу запустил", tree_module.playing is True)
        check(
            "файл загружен",
            tree_module.data is not None and tree_module.total_frames == 2,
            str(tree_module.total_frames),
        )
        check("статус playing", tree_module.status.cget("text") == "playing", tree_module.status.cget("text"))
        check("имя файла в подписи", tree_module.filename.cget("text") == stereo_file.name, tree_module.filename.cget("text"))

        for _ in range(20):
            tree_module.tick(tree_demo, 20.0)
            tree_demo.queue.clear()
        check("дерево-плеер закончил", tree_module.playing is False)
        check("прогресс 100%", float(tree_module.progress.value) == 100.0, str(tree_module.progress.value))
        check("статус finished", tree_module.status.cget("text") == "finished", tree_module.status.cget("text"))
        check(
            "оба канала отправлены",
            [frame[2] for frame in tree_demo.appended] == ["A", "B", "A", "B"],
            str([frame[2] for frame in tree_demo.appended]),
        )
        check(
            "левые 20, правые 80",
            [frame[1][0] for frame in tree_demo.appended] == [20, 80, 20, 80],
            str([frame[1] for frame in tree_demo.appended]),
        )

        tree_module._on_play()
        check("Play снова с нуля", tree_module.playing is True and tree_module.index == 0)
        tree_module.tick(tree_demo, 20.0)
        tree_demo.queue.append(((10, 10, 10, 10), (0, 0, 0, 0), "A"))
        tree_demo.queue.append(((10, 10, 10, 10), (0, 0, 0, 0), "B"))
        tree_module._on_stop()
        check("Stop чистит оба канала", tree_demo.queue == [], str(tree_demo.queue))
        check("Stop статус", tree_module.status.cget("text") == "stopped", tree_module.status.cget("text"))

        print("9b) Перемотка HWL tree")
        tree_seek_app = FakeApp([seek_file], coyote=SimpleNamespace(connected=True))
        tree_seek_module = type(tree_module)()
        tree_seek_module.init(tree_seek_app)
        tree_seek_module.tree.activate(str(seek_file))
        check("дерево: файл играет", tree_seek_module.playing is True)
        tree_seek_app.queue.append(((10, 10, 10, 10), (0, 0, 0, 0), "A"))
        tree_seek_app.queue.append(((10, 10, 10, 10), (0, 0, 0, 0), "B"))
        tree_seek_module.progress.seek(0.75)
        check(
            "дерево: seek 75% индекс",
            tree_seek_module.index == 75,
            str(tree_seek_module.index),
        )
        check(
            "дерево: seek чистит оба канала",
            tree_seek_app.queue == [],
            str(tree_seek_app.queue),
        )
        check("дерево: seek не остановил play", tree_seek_module.playing is True)
        check(
            "дерево: часы после seek",
            tree_seek_module.current.cget("text") == "current: 0:07 / 0:10",
            tree_seek_module.current.cget("text"),
        )
        check(
            "дерево: прогресс после seek",
            abs(float(tree_seek_module.progress.value) - 75.0) < 1e-6,
            str(tree_seek_module.progress.value),
        )
        before_tree_tick = len(tree_seek_app.appended)
        tree_seek_module.tick(tree_seek_app, 20.0)
        check(
            "дерево: играет с новой позиции",
            tree_seek_module.playing is True
            and len(tree_seek_app.appended) > before_tree_tick
            and tree_seek_module.index > 75,
            str((tree_seek_module.playing, tree_seek_module.index)),
        )
        tree_seek_module._on_stop()
        tree_seek_module.progress.seek(0.5)
        check(
            "дерево: seek на паузе",
            tree_seek_module.playing is False
            and tree_seek_module.index == 50
            and tree_seek_module.status.cget("text") == "paused",
            str((tree_seek_module.playing, tree_seek_module.index, tree_seek_module.status.cget("text"))),
        )
        check(
            "дерево: часы на паузе",
            tree_seek_module.current.cget("text") == "current: 0:05 / 0:10",
            tree_seek_module.current.cget("text"),
        )
        tree_seek_module.shutdown(tree_seek_app)

        lonely_tree = FakeApp([stereo_file], coyote=None)
        lonely_tree_module = type(tree_module)()
        lonely_tree_module.init(lonely_tree)
        check(
            "начальный статус ready",
            lonely_tree_module.status.cget("text") == "ready",
            lonely_tree_module.status.cget("text"),
        )
        lonely_tree_module._on_play()
        check(
            "Play без файла",
            lonely_tree_module.status.cget("text") == "no file selected",
            lonely_tree_module.status.cget("text"),
        )
        lonely_tree_module.tree.activate(str(stereo_file))
        check(
            "без Coyote -> not connected",
            lonely_tree_module.status.cget("text") == "not connected",
            lonely_tree_module.status.cget("text"),
        )
        for _ in range(5):
            lonely_tree_module.tick(lonely_tree, 20.0)
        check("без Coyote кадров нет", lonely_tree.appended == [], str(lonely_tree.appended))
        check(
            "без Coyote статус держится",
            lonely_tree_module.status.cget("text") == "not connected",
            lonely_tree_module.status.cget("text"),
        )

        print("10) Реальная библиотека HWL (v2 Yin)")
        library = ROOT / "HWL (v2 Yin)"
        if not library.is_dir():
            check("библиотека HWL отсутствует — пропуск", True)
        else:
            real_files = hwl.scan(library)
            check("файлы библиотеки найдены", len(real_files) > 0, str(len(real_files)))
            if real_files:
                real = hwl.load(real_files[0])
                check("реальный файл читается", len(real.pulses) > 0, str(len(real.pulses)))
                check("реальная длительность", real.duration_s > 0, str(real.duration_s))
                real_wave = hwl.to_waveform(real)
                check("реальная волна собрана", len(real_wave) > 0, str(len(real_wave)))
    finally:
        for path in temp_files:
            path.unlink(missing_ok=True)
        shutil.rmtree(scan_dir, ignore_errors=True)
        shutil.rmtree(tree_dir, ignore_errors=True)

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
