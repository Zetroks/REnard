"""Проверка showcase-модуля wave_lab: генерация кадров и подкачка очереди.

Запуск:  python tools/smoke_wave_lab.py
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

from user_logic.wave_lab import Stub, WaveLab  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


class FakeApp:
    """Приложение без Tk: считает добавленные кадры и очередь."""

    def __init__(self, pending_limit: int = 3, coyote=None) -> None:
        self.frames: list[tuple[list[int], list[int]]] = []
        self.pending = 0
        self.pending_limit = pending_limit
        self.coyote = coyote if coyote is not None else object()

    def pending_frames(self, channel: str = "A") -> int:
        return self.pending

    def append_waveform(self, freqs, ints, channel: str = "A") -> bool:
        if self.coyote is None:
            return False
        self.frames.append((list(freqs), list(ints)))
        self.pending += 1
        return True

    def clear_waveform(self, channel: str = "A"):
        self.pending = 0


def main() -> int:
    module = WaveLab()
    # Ползунки подменяем заглушками: окно в тесте не нужно.
    module.base_freq = Stub(50)
    module.freq_sine_hz = Stub(1.0)
    module.freq_sine_amp = Stub(0)
    module.freq_noise = Stub(0)
    module.base_amp = Stub(60)
    module.amp_sine_hz = Stub(1.0)
    module.amp_sine_amp = Stub(0)
    module.amp_noise = Stub(0)

    print("1) Без синуса и шума кадр ровный")
    freqs, ints = module._frame(0.0)
    check("частота = base", freqs == [50, 50, 50, 50], str(freqs))
    check("амплитуда = base", ints == [60, 60, 60, 60], str(ints))

    print("2) Синус разводит слоты внутри кадра")
    module.freq_sine_amp = Stub(100)
    module.amp_sine_amp = Stub(20)
    freqs, ints = module._frame(0.0)
    check("частота не константа", len(set(freqs)) > 1, str(freqs))
    check("амплитуда не константа", len(set(ints)) > 1, str(ints))
    check("частота в пределах", all(1 <= v <= 255 for v in freqs), str(freqs))
    check("амплитуда в пределах", all(0 <= v <= 100 for v in ints), str(ints))

    print("3) Шум добавляет разброс")
    module.freq_sine_amp = Stub(0)
    module.amp_sine_amp = Stub(0)
    module.freq_noise = Stub(10)
    module.amp_noise = Stub(10)
    seen = {tuple(module._frame(0.0)[0]) for _ in range(5)}
    check("кадры отличаются", len(seen) > 1, str(seen))

    print("4) Значения зажимаются")
    module.freq_sine_amp = Stub(400)
    module.amp_sine_amp = Stub(400)
    module.freq_noise = Stub(0)
    module.amp_noise = Stub(0)
    freqs, ints = module._frame(0.0)
    check("частота не выше 255", max(freqs) <= 255, str(freqs))
    check("частота не ниже 1", min(freqs) >= 1, str(freqs))
    check("амплитуда не выше 100", max(ints) <= 100, str(ints))
    check("амплитуда не ниже 0", min(ints) >= 0, str(ints))

    print("5) Подкачка держит 3 кадра")
    module = WaveLab()
    for name, value in (
        ("base_freq", 50), ("freq_sine_hz", 1.0), ("freq_sine_amp", 0), ("freq_noise", 0),
        ("base_amp", 60), ("amp_sine_hz", 1.0), ("amp_sine_amp", 0), ("amp_noise", 0),
    ):
        setattr(module, name, Stub(value))

    app = FakeApp()
    app.pending = 0
    module.tick(app, 50)
    check("после первого тика 3 кадра", len(app.frames) == 3, str(len(app.frames)))
    module.tick(app, 50)
    check("второй тик ничего не добавил", len(app.frames) == 3, str(len(app.frames)))

    app.pending = 0  # очередь проиграна
    module.tick(app, 100)
    check("после проигрывания снова добирает", len(app.frames) == 6, str(len(app.frames)))
    check("время кадров растёт на 100 мс", abs(module.next_time - 0.6) < 1e-6, str(module.next_time))

    print("6) Без Coyote тик не зависает")
    silent = FakeApp()
    silent.coyote = None
    started = time.monotonic()
    module.tick(silent, 50)
    elapsed = time.monotonic() - started
    check("тик вернулся быстро", elapsed < 0.1, f"{elapsed:.3f} с")
    check("кадров не добавилось", len(silent.frames) == 0, str(len(silent.frames)))

    print("7) append без устройства сообщает False")
    check("append_waveform -> False", silent.append_waveform([10] * 4, [0] * 4) is False)
    check("с устройством -> True", app.append_waveform([10] * 4, [0] * 4) is True)

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
