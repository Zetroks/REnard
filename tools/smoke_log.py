"""Проверка панели лога: шина вывода и окно под панелями PawPrint.

Запуск:  python tools/smoke_log.py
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

from engine import Engine, logbus  # noqa: E402
from ui.main_window import DGMainWindow, apply_dark_theme  # noqa: E402
from ui.widgets import LogView  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


def text_of(widget) -> str:
    return widget.text.get("1.0", "end-1c")


def main() -> int:
    root = tk.Tk()
    root.withdraw()
    apply_dark_theme(root)

    print("1) Виджет лога")
    view = LogView(root, height=3)
    view.set_lines(["первая", "вторая"])
    check("строки выводятся", text_of(view) == "первая\nвторая", repr(text_of(view)))
    view.append("третья")
    check("append дописывает", text_of(view).endswith("третья"))
    check("текст только для чтения", str(view.text.cget("state")) == "disabled")

    print("2) Шина вывода")
    logbus.install()
    before = logbus.version()
    print("строка из print")
    print("строка из stderr", file=sys.stderr)
    lines = logbus.snapshot()
    check("print попал в шину", "строка из print" in lines, str(lines[-4:]))
    check("stderr попал в шину", "строка из stderr" in lines, str(lines[-4:]))
    check("версия выросла", logbus.version() > before)
    check("пустых строк нет", all(line != "" for line in lines[-4:]), str(lines[-4:]))

    print("3) Окно с панелью лога")
    engine = Engine()
    window = DGMainWindow(engine)
    window.withdraw()
    try:
        check("панель создана", hasattr(window, "log_view"))
        print("сообщение для панели")
        window._refresh_log()
        shown = text_of(window.log_view)
        check("сообщение видно в панели", "сообщение для панели" in shown, shown[-200:])
        window._refresh_log()  # без новых строк ничего не ломается
        check("панель не дублирует", text_of(window.log_view).count("сообщение для панели") == 1)
    finally:
        window.destroy()
        engine.stop()
        root.destroy()

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
