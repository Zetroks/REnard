"""Проверка numpy-DSL (engine.frame) и showcase-модуля numpy_lab.

Запуск:  python tools/smoke_frame.py
"""

from __future__ import annotations

import math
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

import numpy as np  # noqa: E402

from engine import Frame  # noqa: E402
from user_logic.numpy_lab import NumpyLab  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


class FakeApp:
    def __init__(self, coyote=None) -> None:
        self.coyote = coyote if coyote is not None else object()
        self.frames: list[tuple[list[int], list[int]]] = []
        self.pending = 0

    def pending_frames(self, channel: str = "A") -> int:
        return self.pending

    def append_waveform(self, freqs, ints, channel: str = "A") -> bool:
        if self.coyote is None:
            return False
        self.frames.append((list(freqs), list(ints)))
        self.pending += 1
        return True

    def clear_waveform(self, channel: str = "A") -> None:
        self.pending = 0


def main() -> int:
    print("1) Времена слотов")
    frame = Frame(1.0)
    check("4 слота", len(frame) == 4)
    check("t начинается с time", abs(frame.t[0] - 1.0) < 1e-9)
    check("шаг 25 мс", abs(frame.t[1] - 1.025) < 1e-9, str(frame.t))

    print("2) Сигналы")
    f = Frame(0.0)
    sine = f.sin(1.0, amp=2.0)
    check("sin совпадает с numpy", np.allclose(sine, 2 * np.sin(2 * math.pi * f.t)))
    check("cos совпадает", np.allclose(f.cos(1.0), np.cos(2 * math.pi * f.t)))
    check("saw в [-1,1]", np.all(np.abs(f.saw(2.0)) <= 1.0 + 1e-9))
    check("square = ±1", set(np.unique(f.square(2.0))).issubset({-1.0, 1.0}))
    check("triangle в [-1,1]", np.all(np.abs(f.triangle(1.0)) <= 1.0 + 1e-9))
    check("ramp от 0 к 1", np.allclose(f.ramp(0, 1), [0, 1 / 3, 2 / 3, 1]))
    check("lfo в диапазоне", np.all((f.lfo(1.0, 10, 20) >= 10) & (f.lfo(1.0, 10, 20) <= 20)))
    check("beat = среднее", np.allclose(f.beat(1.0, 2.0), (f.sin(1.0) + f.sin(2.0)) / 2))

    print("3) Сборка через +=")
    frame = Frame(0.0, freq=50, amp=60)
    frame += f.sin(1.0) * 10
    check("амплитуда прибавилась", np.allclose(frame.amp, 60 + f.sin(1.0) * 10), str(frame.amp))
    check("частота не тронута", np.allclose(frame.freq, 50))
    frame.add_freq(f.sin(2.0) * 5)
    check("частота прибавилась", np.allclose(frame.freq, 50 + f.sin(2.0) * 5), str(frame.freq))

    print("4) Выход в B0")
    frame = Frame(0.0, freq=300, amp=-5)
    check("частота зажата 255", frame.freqs == [255] * 4, str(frame.freqs))
    frame = Frame(0.0, freq=0.2, amp=180)
    check("частота не ниже 1", frame.freqs == [1] * 4, str(frame.freqs))
    check("амплитуда не выше 100", frame.ints == [100] * 4, str(frame.ints))
    frame = Frame(0.0, freq=50, amp=-3)
    check("амплитуда не ниже 0", frame.ints == [0] * 4, str(frame.ints))
    frame = Frame(0.0, freq=12.4, amp=49.6)
    check("округление", frame.freqs == [12] * 4 and frame.ints == [50] * 4, str(frame.freqs))

    print("5) Шум")
    uniform = Frame(0.0).noise(3.0)
    check("uniform в пределах", np.all(np.abs(uniform) <= 3.0), str(uniform))
    normal = Frame(0.0).noise(5.0, kind="normal")
    check("normal даёт разброс", len(set(np.round(normal, 6))) > 1, str(normal))

    print("6) send()")
    app = FakeApp()
    frame = Frame(0.0, freq=50, amp=60)
    check("send вернул True", frame.send(app, "A") is True)
    check("кадр в приложении", app.frames == [([50] * 4, [60] * 4)], str(app.frames))
    silent = FakeApp()
    silent.coyote = None
    check("без Coyote send False", frame.send(silent, "A") is False)

    print("7) Модуль numpy_lab собирает кадры")
    module = NumpyLab()
    for name, value in (
        ("base_freq", 60), ("base_amp", 55),
        ("freq_amp", 25), ("freq_noise", 0), ("freq_hz", 1.0),
        ("amp_amp", 30), ("amp_noise", 0), ("amp_hz", 1.5),
    ):
        setattr(module, name, _Stub(value))
    module.freq_shape = _Stub("sin")
    module.amp_shape = _Stub("square")

    built = module.build(0.0)
    check("кадр собран", isinstance(built, Frame))
    check("частота в границах", all(1 <= v <= 255 for v in built.freqs), str(built.freqs))
    check("амплитуда в границах", all(0 <= v <= 100 for v in built.ints), str(built.ints))
    check("частота гуляет", len(set(built.freqs)) > 1, str(built.freqs))
    check("меандр даёт два уровня", len(set(built.ints)) <= 2, str(built.ints))

    for shape in NumpyLab.SHAPES:
        module.freq_shape = _Stub(shape)
        module.amp_shape = _Stub(shape)
        sample = module.build(0.7)
        check(f"форма {shape}", len(sample.ints) == 4 and all(0 <= v <= 100 for v in sample.ints))

    print("8) Тик держит 3 кадра")
    app = FakeApp()
    module.tick(app, 50)
    check("три кадра", len(app.frames) == 3, str(len(app.frames)))
    module.tick(app, 50)
    check("без проигрывания не растёт", len(app.frames) == 3, str(len(app.frames)))
    app.pending = 0
    module.tick(app, 50)
    check("добирает", len(app.frames) == 6, str(len(app.frames)))

    print("9) Без Coyote тик не зависает")
    silent = FakeApp()
    silent.coyote = None
    started = time.monotonic()
    module.tick(silent, 50)
    check("вернулся быстро", time.monotonic() - started < 0.1)

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


class _Stub:
    def __init__(self, value) -> None:
        self.value = value

    def get(self):
        return self.value


if __name__ == "__main__":
    raise SystemExit(main())
