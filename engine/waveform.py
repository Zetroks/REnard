"""Волны импульсов: файлы, кадры и проигрывание.

Один кадр = одно выходное окно 100 мс = 4 пары «частота (10…240) / интенсивность (0…100)».
Волна проигрывается по внутренним часам: индекс кадра = прошедшее время // 100 мс.
Цикличность — параметр волны (`loop`), по умолчанию включена.
"""

from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

FRAME_MS = 100  # длительность одного кадра B0


def clean_freq(value, minimum: int = 10, maximum: int = 240) -> int:
    """Частота — период в мс. 10…240 по спецификации; extended — 1…255."""
    return max(minimum, min(maximum, int(value)))


def clean_int(value) -> int:
    return max(0, min(100, int(value)))


@dataclass(frozen=True)
class WaveFrame:
    """4 пары на канал: частоты и интенсивности внутри одного окна 100 мс."""

    freqs: tuple[int, int, int, int]
    ints: tuple[int, int, int, int]

    def bytes(self) -> tuple[bytes, bytes]:
        return bytes(self.freqs), bytes(self.ints)


class Waveform:
    """Именованная последовательность кадров.

    `extended=True` разрешает частоты ниже 10 (короткие периоды, >100 Гц).
    Протокол V3 документирует только 10…240; что реально примет устройство —
    проверяется на железе (`tools/freq_probe.py`).
    """

    def __init__(
        self,
        name: str,
        frames: Iterable[WaveFrame],
        loop: bool = True,
        extended: bool = False,
    ) -> None:
        self.name = name
        self.frames: tuple[WaveFrame, ...] = tuple(frames)
        self.loop = loop
        self.extended = extended
        if not self.frames:
            raise ValueError("waveform has no frames")

    def __len__(self) -> int:
        return len(self.frames)

    def __repr__(self) -> str:
        return f"Waveform({self.name!r}, frames={len(self.frames)}, loop={self.loop})"

    # ------------------------------------------------------------------ загрузка
    @classmethod
    def load(cls, path: str | Path) -> "Waveform":
        file = Path(path)
        data = json.loads(file.read_text(encoding="utf-8"))
        extended = bool(data.get("extended", False))
        minimum = 1 if extended else 10
        maximum = 255 if extended else 240
        frames: list[WaveFrame] = []
        for raw in data.get("frames") or []:
            freqs = tuple(clean_freq(v, minimum, maximum) for v in raw.get("freq") or [])
            ints = tuple(clean_int(v) for v in raw.get("int") or [])
            if len(freqs) != 4 or len(ints) != 4:
                raise ValueError(f"{file.name}: each frame must have 4 values")
            frames.append(WaveFrame(freqs, ints))  # type: ignore[arg-type]
        if not frames:
            raise ValueError(f"{file.name}: no frames")
        return cls(
            str(data.get("name") or file.stem),
            frames,
            loop=bool(data.get("loop", True)),
            extended=extended,
        )

    @classmethod
    def constant(
        cls,
        freqs: Iterable[int],
        ints: Iterable[int],
        name: str = "manual",
        extended: bool = False,
    ) -> "Waveform":
        """Волна из одного кадра — постоянный выход (как тестовая панель)."""
        minimum = 1 if extended else 10
        maximum = 255 if extended else 240
        return cls(
            name,
            [
                WaveFrame(
                    tuple(clean_freq(v, minimum, maximum) for v in freqs),  # type: ignore[arg-type]
                    tuple(clean_int(v) for v in ints),  # type: ignore[arg-type]
                )
            ],
            loop=True,
            extended=extended,
        )


class FrameQueue:
    """Очередь кадров, которую наполняет модуль, а вычитывает цикл B0.

    Потокобезопасна на уровне отдельных append/pop (модуль пишет из Tk-потока,
    цикл читает из asyncio-потока). При переполнении выбрасывается самый старый
    кадр — так задержка не растёт бесконечно.
    """

    def __init__(self, capacity: int = 100) -> None:
        self.capacity = max(1, capacity)
        self._frames: deque[WaveFrame] = deque()
        self.dropped = 0

    def __len__(self) -> int:
        return len(self._frames)

    def append(self, frame: WaveFrame) -> None:
        if len(self._frames) >= self.capacity:
            self._frames.popleft()
            self.dropped += 1
        self._frames.append(frame)

    def pop(self) -> Optional[WaveFrame]:
        return self._frames.popleft() if self._frames else None

    def clear(self) -> None:
        self._frames.clear()


class WavePlayer:
    """Источник кадров по времени. Не циклическая волна заканчивается и отдаёт None."""

    def __init__(self, waveform: Waveform, loop: Optional[bool] = None, started_ms: float = 0.0) -> None:
        self.waveform = waveform
        self.loop = waveform.loop if loop is None else loop
        self.started_ms = started_ms
        self.finished = False

    def reset(self, now_ms: float) -> None:
        self.started_ms = now_ms
        self.finished = False

    def frame_at(self, now_ms: float) -> Optional[WaveFrame]:
        total = len(self.waveform)
        index = int((now_ms - self.started_ms) // FRAME_MS)
        if index < 0:
            index = 0
        if index >= total:
            if not self.loop:
                self.finished = True
                return None
            index %= total
        return self.waveform.frames[index]
