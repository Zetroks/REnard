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
from ui.module_ui import ModuleWindow  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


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
    def __init__(self, length: int = 400, maximum: float = 100) -> None:
        self.length = length
        self.maximum = maximum
        self.value = 0

    def configure(self, **kwargs) -> None:
        for key, value in kwargs.items():
            setattr(self, key, value)

    def cget(self, key):
        return getattr(self, key, "")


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
    def __init__(self) -> None:
        self.widgets: list = []
        self.layout_mode = "column"

    def layout(self, mode: str = "column") -> None:
        self.layout_mode = mode

    def group(self, caption: str = "", layout: str = "column") -> "FakeGroup":
        widget = FakeGroup()
        widget.layout(layout)
        self.widgets.append(widget)
        return widget

    def button(self, text: str, **kwargs) -> FakeButton:
        widget = FakeButton(text, **kwargs)
        self.widgets.append(widget)
        return widget

    def progress(self, length: int = 400, maximum: float = 100) -> FakeProgress:
        widget = FakeProgress(length, maximum)
        self.widgets.append(widget)
        return widget

    def label(self, text: str) -> FakeLabel:
        widget = FakeLabel(text)
        self.widgets.append(widget)
        return widget


class FakeWindow(FakeGroup):
    def __init__(self, title: str = "", size: tuple[int, int] = (0, 0)) -> None:
        super().__init__()
        self.title = title
        self.size = size
        self.layout_mode = "grid"

    def scroll(self, height: int = 280) -> FakeScroll:
        widget = FakeScroll()
        self.widgets.append(widget)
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

    def load_hwl(self, path):
        try:
            return hwl.load(Path(path))
        except (OSError, ValueError):
            return None

    def hwl_frame(self, data, index: int, *, amp_scale: float = 1.0):
        if data is None or index < 0 or index >= data.frame_count:
            return None
        return hwl.frame_values(data, index, amp_scale=amp_scale)

    def append_waveform(self, freqs, ints, channel: str = "A") -> bool:
        frame = (tuple(freqs), tuple(ints), channel)
        self.appended.append(frame)
        self.queue.append(frame)
        return True

    def pending_frames(self, channel: str = "A") -> int:
        return len(self.queue)

    def clear_waveform(self, channel: str = "A") -> None:
        self.queue.clear()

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

        print("5) ModuleApp.play_hwl")
        engine = FakeEngine(FakeCoyote())
        app = ModuleApp(engine)
        check(
            "относительный путь играет",
            app.play_hwl(play_file.name, channel="B", loop=False) is True,
            str(engine.logs[-1:]),
        )
        played, channel, loop = engine.coyote.calls[-1]
        check("ambient получил Waveform", isinstance(played, Waveform))
        check("канал B", channel == "B", str(channel))
        check("loop=False", loop is False)
        check("2 кадра в ambient", len(played) == 2, str(len(played)))

        check("нет файла -> False", app.play_hwl("no_such_file.hwl") is False)
        check("ошибка в логе", any("hwl" in line for line in engine.logs), str(engine.logs[-1:]))
        check("плохой файл -> False", app.play_hwl(bad_file.name) is False)

        scaled_engine = FakeEngine(FakeCoyote())
        ModuleApp(scaled_engine).play_hwl(play_file.name, amp_scale=0.5)
        scaled_waveform = scaled_engine.coyote.calls[-1][0]
        check("amp_scale у play_hwl", scaled_waveform.frames[0].ints[0] == 50, str(scaled_waveform.frames[0].ints))

        no_coyote = FakeEngine(None)
        check("без Coyote -> False", ModuleApp(no_coyote).play_hwl(play_file.name) is False)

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
        check("кадров отправлено", len(demo.appended) == 3, str(len(demo.appended)))
        expected = ((18, 18, 18, 18), (50, 50, 50, 50), "A")
        check("кадры по формуле HWL", all(frame == expected for frame in demo.appended), str(demo.appended[:1]))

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
        finally:
            window.close()
            root.destroy()

        print("8) Реальная библиотека HWL (v2 Yin)")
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

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
