"""Общая шина вывода: всё, что печатается в консоль, показывается в окне лога.

Нужна по двум причинам:
  * в собранном exe (без консоли) `print` некуда писать — шина это переживает;
  * ошибки модулей и устройств удобнее видеть в интерфейсе, чем в консоли.
"""

from __future__ import annotations

import threading
from collections import deque
from typing import Optional

MAX_LINES = 2000

_lines: deque[str] = deque(maxlen=MAX_LINES)
_lock = threading.Lock()
_version = 0
_partial = ""  # незавершённая строка: print пишет текст и "\n" отдельными вызовами


def push(text: str) -> None:
    """Добавить текст (может быть многострочным) из любого потока."""
    global _version, _partial
    if not text:
        return
    with _lock:
        _partial += str(text)
        while "\n" in _partial:
            line, _partial = _partial.split("\n", 1)
            _lines.append(line)
        if len(_partial) > 4000:  # очень длинная строка без перевода — сбрасываем
            _lines.append(_partial)
            _partial = ""
        _version += 1


def snapshot() -> list[str]:
    with _lock:
        lines = list(_lines)
        if _partial:
            lines.append(_partial)
        return lines


def version() -> int:
    return _version


class Tee:
    """Поток-обёртка: пишет в шину и, если он есть, в исходный поток."""

    def __init__(self, stream=None) -> None:
        self._stream = stream

    def write(self, text) -> int:
        if not isinstance(text, str):
            text = str(text)
        push(text)
        stream = self._stream
        if stream is not None:
            try:
                stream.write(text)
            except Exception:  # noqa: BLE001
                pass
        return len(text)

    def flush(self) -> None:
        stream = self._stream
        if stream is not None:
            try:
                stream.flush()
            except Exception:  # noqa: BLE001
                pass

    def isatty(self) -> bool:
        return False

    def fileno(self) -> int:
        stream = self._stream
        if stream is None:
            raise OSError("нет файлового дескриптора: консоль отсутствует")
        return stream.fileno()


def install() -> None:
    """Подменяет sys.stdout / sys.stderr на Tee (в том числе если их нет вовсе)."""
    import sys

    if not isinstance(sys.stdout, Tee):
        sys.stdout = Tee(sys.stdout)
    if not isinstance(sys.stderr, Tee):
        sys.stderr = Tee(sys.stderr)
