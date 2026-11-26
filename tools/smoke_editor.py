"""Проверка редактора модулей: загрузка, подсветка, номера строк, дополнение, блокировка.

Запуск:  python tools/smoke_editor.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

import tkinter as tk  # noqa: E402

from ui import editor_window  # noqa: E402
from ui.editor_window import CodeEditor  # noqa: E402

FAILURES: list[str] = []
SAMPLE = """from engine import LedColor
LedColor.
"""


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


def main() -> int:
    sample_path = ROOT / ".tmp_editor_sample.py"
    sample_path.write_text(SAMPLE, encoding="utf-8")

    root = tk.Tk()
    root.withdraw()
    engine = SimpleNamespace(started=False, user_module_path=None)
    editor = None
    try:
        editor = CodeEditor(root, engine, sample_path)
        editor.withdraw()

        print("1) Загрузка файла")
        content = editor.text.get("1.0", "end-1c")
        check("текст совпадает", content == SAMPLE, repr(content[:30]))

        print("2) Номера строк")
        gutter_lines = editor.gutter.get("1.0", "end-1c").splitlines()
        expected_lines = content.count("\n") + 1
        check(
            "количество совпадает",
            len(gutter_lines) == expected_lines,
            f"{len(gutter_lines)} != {expected_lines}",
        )
        check("нумерация с 1", gutter_lines[:2] == ["1", "2"], str(gutter_lines[:2]))

        print("3) Подсветка синтаксиса")
        if editor_window.PYGMENTS:
            tagged = [name for name in editor_window.TAGS if editor.text.tag_ranges(name)]
            check("теги ключевых слов", "keyword" in tagged, str(tagged))
            check("тегов больше одного", len(tagged) >= 2, str(tagged))
        else:
            print("  SKIP  pygments не установлен")

        print("4) Автодополнение")
        names = editor.completion_names(SAMPLE, 2, 9)
        check("что-то предложено", bool(names), str(names[:5]))
        if editor_window.JEDI:
            check("jedi знает LedColor.YELLOW", "YELLOW" in names, str([n for n in names if n.isupper()][:6]))
        else:
            print("  SKIP  jedi не установлен (работает запасной список)")

        editor.text.mark_set("insert", "2.9")
        editor._on_complete()
        check("попап открылся", editor._popup is not None)
        if editor._popup_list is not None:
            check("в попапе есть элементы", editor._popup_list.size() > 0, str(editor._popup_list.size()))
            editor._popup_list.selection_clear(0, "end")
            for index in range(editor._popup_list.size()):
                if editor._popup_list.get(index) == "YELLOW":
                    editor._popup_list.selection_set(index)
                    break
            if "YELLOW" in [editor._popup_list.get(i) for i in range(editor._popup_list.size())]:
                editor._apply_completion()
                check(
                    "подстановка в текст",
                    editor.text.get("2.0", "2.end").strip() == "LedColor.YELLOW",
                    editor.text.get("2.0", "2.end"),
                )
        editor._hide_popup()

        print("4b) Подсказка по сигнатуре")
        call = "from engine import Waveform\nWaveform("
        if editor_window.JEDI:
            hint = editor.signature_text(call, 2, 9)
            check("сигнатура найдена", "Waveform" in hint, repr(hint))
            check("параметры видны", "loop" in hint, repr(hint))

            editor.text.delete("1.0", "end")
            editor.text.insert("1.0", call)
            editor.text.mark_set("insert", "2.9")
            editor._refresh_signature()
            check("после «(» подсказка показана", editor._signature is not None)

            editor._hide_signature()
            editor.text.insert("insert", ")")
            editor._refresh_signature()
            check("после «)» подсказка скрыта", editor._signature is None)

            editor.text.mark_set("insert", "2.9")
            editor._force_signature()
            check("Ctrl+Shift+Space показывает принудительно", editor._signature is not None)
            editor._hide_signature()

            editor.text.delete("1.0", "end")
            editor.text.insert("1.0", SAMPLE)
            editor._highlight()
        else:
            print("  SKIP  jedi не установлен")

        print("4b2) Подсказка без типа у app (своя таблица)")
        untyped = "def init(self, app):\n    app.play_ambient("
        fallback = editor.fallback_signature(untyped, 2, 21)
        check("своя подпись для app.play_ambient", "play_ambient(" in fallback, repr(fallback))
        check("параметры из таблицы", "source" in fallback and "loop" in fallback, repr(fallback))
        combined = editor.signature_text(untyped, 2, 21)
        check("и через signature_text", "play_ambient(" in combined, repr(combined))
        check(
            "coyote.play_temp тоже находится",
            "play_temp(" in editor.fallback_signature("coyote.play_temp(", 1, 17),
        )
        check(
            "неизвестный метод -> пусто",
            editor.fallback_signature("app.no_such_method(", 1, 18) == "",
        )

        editor.text.delete("1.0", "end")
        editor.text.insert("1.0", untyped)
        editor.text.mark_set("insert", "2.21")
        editor._refresh_signature()
        check("тултип для app.play_ambient показан", editor._signature is not None)
        check(
            "в тултипе есть play_ambient",
            "play_ambient(" in editor._signature_var.get(),
            editor._signature_var.get(),
        )
        editor._hide_signature()

        print("4c) Подсветка и горячие клавиши")
        check("pygments найден", editor_window.PYGMENTS is True)
        check("Ctrl+Shift+Space привязан", bool(editor.bind("<Control-Shift-space>")))
        for pattern in ("<Control-Left>", "<Control-Right>", "<Control-BackSpace>", "<Control-Delete>"):
            check(f"биндинг {pattern}", bool(editor.text.bind(pattern)))

        print("4d) Перемещение по словам, как в IDE")
        code = "self.foo(bar + baz)"
        check("влево от конца -> bar start", editor.word_target(code, len(code), -1) == code.index("baz"), str(editor.word_target(code, len(code), -1)))
        check("влево от baz -> bar start", editor.word_target(code, code.index("baz"), -1) == code.index("bar"), str(editor.word_target(code, code.index("baz"), -1)))
        check("влево от bar -> foo", editor.word_target(code, code.index("bar"), -1) == code.index("foo"), str(editor.word_target(code, code.index("bar"), -1)))
        check("вправо от начала -> точка", editor.word_target(code, 0, 1) == 4, str(editor.word_target(code, 0, 1)))
        check("вправо с точки -> начало foo", editor.word_target(code, 4, 1) == 5, str(editor.word_target(code, 4, 1)))

        editor.text.delete("1.0", "end")
        editor.text.insert("1.0", code)
        editor.text.mark_set("insert", "1.19")
        editor._move_word(-1, False)
        check("Ctrl+Left двигает на слово", editor.text.index("insert") == "1.15", editor.text.index("insert"))
        editor.text.tag_add("sel", "1.15", "1.19")
        editor._move_word(-1, True)
        check("Ctrl+Shift+Left выделяет", len(editor.text.tag_ranges("sel")) == 2)
        editor.text.mark_set("insert", "1.19")
        editor.text.tag_remove("sel", "1.0", "end")
        editor._delete_word(-1)
        check("Ctrl+Backspace режет слово", editor.text.get("1.0", "1.end") == "self.foo(bar + ", editor.text.get("1.0", "1.end"))
        editor.text.delete("1.0", "end")
        editor.text.insert("1.0", SAMPLE)
        editor._highlight()

        print("4e) Ctrl+C/V в любой раскладке")
        check("Ctrl+C обрабатывается", editor._on_ctrl_key(SimpleNamespace(keycode=67)) == "break")
        check("Ctrl+V обрабатывается", editor._on_ctrl_key(SimpleNamespace(keycode=86)) == "break")
        check("Ctrl+X обрабатывается", editor._on_ctrl_key(SimpleNamespace(keycode=88)) == "break")
        check("Ctrl+A выделяет всё", editor._on_ctrl_key(SimpleNamespace(keycode=65)) == "break")
        check("Ctrl+S не перехватывается", editor._on_ctrl_key(SimpleNamespace(keycode=83)) is None)

        print("5) Блокировка при запущенной сессии")
        check("править можно", editor._can_edit() is True)
        engine.started = True
        engine.user_module_path = str(sample_path)
        editor._refresh_lock()
        check("править нельзя", editor._can_edit() is False)
        check("кнопка сохранения заблокирована", str(editor.save_button.cget("state")) == "disabled")
        check("предупреждение показано", "Остановите" in editor.banner_var.get(), editor.banner_var.get())

        print("6) Сохранение")
        engine.started = False
        editor._refresh_lock()
        editor.text.delete("1.0", "end")
        editor.text.insert("1.0", "# edited\n")
        editor._on_save()
        check("файл записан", sample_path.read_text(encoding="utf-8") == "# edited\n")
        check("флаг dirty снят", editor.dirty is False)
    finally:
        if editor is not None:
            editor.destroy()
        root.destroy()
        sample_path.unlink(missing_ok=True)

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
