"""Кадр 100 мс как набор numpy-сигналов: маленький DSL для живых волн.

Идея: модуль в `tick` собирает кадр из синусов, шума и прочих сигналов, а очередь
`append_waveform` его проигрывает.

    frame = Frame(t, freq=50, amp=60)
    frame.add_freq(frame.sin(1.0) * 20 + frame.noise(2))
    frame += frame.sin(1.5, phase=1.0) * 25 + frame.noise(3)
    frame.send(app, "A")

`frame.freq` и `frame.amp` — обычные numpy-массивы по 4 слота (25 мс каждый),
поэтому с ними работают `+`, `*`, `np.clip` и всё остальное.
"""

from __future__ import annotations

import math
from typing import Iterable, Optional

try:  # numpy нужен только этому модулю, остальное приложение работает без него
    import numpy as np
except ImportError:  # pragma: no cover - зависит от окружения
    np = None  # type: ignore[assignment]

SLOTS = 4
SLOT_S = 0.025  # 25 мс
FRAME_S = SLOTS * SLOT_S


def _require_numpy() -> None:
    if np is None:
        raise RuntimeError(
            "engine.frame requires numpy: python -m pip install numpy "
            "(or put the package into _vendor)"
        )


class Frame:
    """Один кадр B0: 4 слота по 25 мс.

    `frame.t` — времена слотов (numpy-массив), `frame.freq` и `frame.amp` — значения.
    `frame += x` складывает с амплитудой (удобно для основного сигнала),
    для частоты есть `frame.add_freq(x)`.
    """

    def __init__(
        self,
        time: float = 0.0,
        *,
        freq: float = 0.0,
        amp: float = 0.0,
        slots: int = SLOTS,
    ) -> None:
        _require_numpy()
        self.time = float(time)
        self.slots = max(1, int(slots))
        self.t = self.time + np.arange(self.slots, dtype=float) * SLOT_S
        self.freq = np.full(self.slots, float(freq), dtype=float)
        self.amp = np.full(self.slots, float(amp), dtype=float)

    # ---------------------------------------------------------------- сигналы
    def sin(self, hz: float, phase: float = 0.0, amp: float = 1.0):
        """Синус по времени слотов: 1 Гц — один период в секунду (20 кадров)."""
        return amp * np.sin(2.0 * math.pi * hz * self.t + phase)

    def cos(self, hz: float, phase: float = 0.0, amp: float = 1.0):
        return amp * np.cos(2.0 * math.pi * hz * self.t + phase)

    def saw(self, hz: float, phase: float = 0.0, amp: float = 1.0):
        """Пила от -1 до 1."""
        position = (hz * self.t + phase / (2.0 * math.pi)) % 1.0
        return amp * (2.0 * position - 1.0)

    def square(self, hz: float, phase: float = 0.0, amp: float = 1.0):
        """Меандр: строго +amp / -amp (без нуля в точках перехода)."""
        return amp * np.where(np.sin(2.0 * math.pi * hz * self.t + phase) >= 0.0, 1.0, -1.0)

    def triangle(self, hz: float, phase: float = 0.0, amp: float = 1.0):
        position = (hz * self.t + phase / (2.0 * math.pi)) % 1.0
        return amp * (4.0 * np.abs(position - 0.5) - 1.0)

    def noise(self, amount: float = 1.0, kind: str = "uniform"):
        """Случайные смещения: uniform — равномерно, normal — гауссиана."""
        if kind == "normal":
            return np.random.normal(0.0, amount, self.slots)
        return np.random.uniform(-amount, amount, self.slots)

    def ramp(self, start: float = 0.0, end: float = 1.0):
        """Линейка по слотам: от start к end за кадр."""
        return np.linspace(float(start), float(end), self.slots)

    def beat(self, hz1: float, hz2: float, amp: float = 1.0):
        """Биения двух синусов — медленная волна громкости поверх несущей."""
        return amp * (self.sin(hz1) + self.sin(hz2)) / 2.0

    def lfo(self, hz: float, low: float, high: float, phase: float = 0.0):
        """Синус, растянутый в диапазон low…high."""
        unit = 0.5 + 0.5 * np.sin(2.0 * math.pi * hz * self.t + phase)
        return low + (high - low) * unit

    def const(self, value: float):
        return np.full(self.slots, float(value), dtype=float)

    def scale(self, values: Iterable[float]):
        """Растянуть произвольный список значений на все слоты кадра."""
        return np.interp(
            np.linspace(0.0, 1.0, self.slots),
            np.linspace(0.0, 1.0, max(1, len(list(values)))),
            np.asarray(list(values), dtype=float),
        )

    # ---------------------------------------------------------------- сборка
    def add_freq(self, values) -> "Frame":
        self.freq = self.freq + np.asarray(values, dtype=float)
        return self

    def add_amp(self, values) -> "Frame":
        self.amp = self.amp + np.asarray(values, dtype=float)
        return self

    def __iadd__(self, other) -> "Frame":
        """`frame += ...` складывает с амплитудой."""
        return self.add_amp(other)

    def __isub__(self, other) -> "Frame":
        return self.add_amp(-np.asarray(other, dtype=float))

    def __imul__(self, factor) -> "Frame":
        self.freq = self.freq * float(factor)
        self.amp = self.amp * float(factor)
        return self

    # ---------------------------------------------------------------- выход
    def clamped(self) -> "Frame":
        """Копия с обрезанными значениями: частота 1…255, амплитуда 0…100."""
        copy = Frame(self.time, slots=self.slots)
        copy.freq = np.clip(self.freq, 1.0, 255.0)
        copy.amp = np.clip(self.amp, 0.0, 100.0)
        return copy

    @property
    def freqs(self) -> list[int]:
        """Целые значения частоты для B0 (1…255)."""
        return [int(max(1, min(255, round(float(value))))) for value in self.freq]

    @property
    def ints(self) -> list[int]:
        """Целые значения интенсивности для B0 (0…100)."""
        return [int(max(0, min(100, round(float(value))))) for value in self.amp]

    def send(self, app, channel: str = "A") -> bool:
        """Отправить кадр в живую очередь канала. False — Coyote не подключён."""
        return app.append_waveform(self.freqs, self.ints, channel)

    def __len__(self) -> int:
        return self.slots

    def __repr__(self) -> str:
        return f"Frame(t={self.time:.3f}, freq={self.freqs}, amp={self.ints})"
