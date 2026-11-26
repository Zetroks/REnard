"""Окно редактора модулей: подсветка Pygments, номера строк, автодополнение Jedi.

Отдельный Toplevel. Горячей перезагрузки нет: пока сессия запущена на этом файле,
сохранение заблокировано — сначала Stop, потом правка, потом Start.
"""

from __future__ import annotations

import inspect
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:  # подсветка
    from pygments import lex
    from pygments.lexers import PythonLexer
    from pygments.token import (
        Comment,
        Keyword,
        Name,
        Number,
        Operator,
        String,
    )

    PYGMENTS = True
except Exception:  # noqa: BLE001
    PYGMENTS = False

try:  # автодополнение
    import jedi

    # Кэш jedi по умолчанию пишется в %LOCALAPPDATA%; в ограниченных средах это
    # может быть запрещено, поэтому держим его рядом с проектом.
    _JEDI_CACHE = Path(__file__).resolve().parent.parent / ".jedi_cache"
    _JEDI_CACHE.mkdir(exist_ok=True)
    jedi.settings.cache_directory = str(_JEDI_CACHE)

    JEDI = True
except Exception:  # noqa: BLE001
    JEDI = False


def _build_signature_table() -> dict[str, str]:
    """Свои сигнатуры API: jedi не выведет тип `app`, если он не аннотирован."""
    table: dict[str, str] = {}
    try:
        from engine.device import CoyoteDevice, PawPrintDevice
        from engine.module import ModuleApp
    except Exception:  # noqa: BLE001
        return table

    owners = ((ModuleApp, "app"), (CoyoteDevice, "coyote"), (PawPrintDevice, "pawprint"))
    for owner, prefix in owners:
        for name, member in inspect.getmembers(owner):
            if name.startswith("_") or not callable(member):
                continue
            if isinstance(inspect.getattr_static(owner, name), property):
                continue
            try:
                signature = inspect.signature(member)
            except (TypeError, ValueError):
                continue
            params: list[str] = []
            for key, value in signature.parameters.items():
                if key == "self":
                    continue
                if value.default is inspect.Parameter.empty:
                    params.append(key)
                else:
                    params.append(f"{key}={value.default!r}")
            rendered = f"{name}({', '.join(params)})"
            table[f"{prefix}.{name}"] = rendered
            table.setdefault(name, rendered)
    return table


API_SIGNATURES = _build_signature_table()

BG = "#1e1f29"
FG = "#f8f8f2"
GUTTER_BG = "#16171d"
GUTTER_FG = "#5c6370"

# Запасной список, если jedi не установлен.
FALLBACK_NAMES = [
    "app", "self", "init", "tick", "shutdown", "on_button", "on_frame", "on_event",
    "on_wheel", "on_intensity", "play_ambient", "play_temp", "stop_pulses",
    "pawprint", "pawprints", "coyote", "log", "set_led", "set_led_blink",
    "LedColor", "Module", "Waveform", "WaveFrame", "set_intensity", "get_intensity",
    "pressed", "key", "frame", "device", "True", "False", "None", "range", "len",
]

TAGS = {
    "keyword": "#ff79c6",
    "string": "#f1fa8c",
    "comment": "#6272a4",
    "number": "#bd93f9",
    "function": "#50fa7b",
    "class": "#8be9fd",
    "builtin": "#8be9fd",
    "operator": "#ff79c6",
    "decorator": "#f1fa8c",
}


def _tag_for(token):
    if token in Comment:
        return "comment"
    if token in Keyword:
        return "keyword"
    if token in String:
        return "string"
    if token in Number:
        return "number"
    if token in Name.Function:
        return "function"
    if token in Name.Class:
        return "class"
    if token in Name.Builtin:
        return "builtin"
    if token in Name.Decorator:
        return "decorator"
    if token in Operator:
        return "operator"
    return None


class CodeEditor(tk.Toplevel):
    """Редактор одного файла."""

    def __init__(self, master, engine, path: str | Path | None = None) -> None:
        super().__init__(master)
        self.engine = engine
        self.path: Path | None = Path(path) if path else None
        self.dirty = False
        self._popup: tk.Toplevel | None = None
        self._popup_list: tk.Listbox | None = None
        self._signature: tk.Toplevel | None = None
        self._signature_var = tk.StringVar(master=self, value="")

        self.title("Редактор модуля")
        self.geometry("1000x680")
        self.minsize(700, 420)
        self.configure(bg=BG)

        self._build_toolbar()
        self._build_banner()
        self._build_editor()
        self._build_status()

        self.bind("<Control-s>", self._on_save)
        self.bind("<Control-S>", self._on_save)
        self.bind("<Control-space>", self._on_complete)
        self.bind("<Control-Shift-space>", self._force_signature)
        self.bind("<F2>", self._force_signature)
        self.bind("<Escape>", self._on_escape)

        if self.path is not None:
            self.load_file()
        self._refresh_lock()
        self._update_status("готов")
        if not PYGMENTS:
            self._update_status("подсветка отключена: не найден pygments")
        if not JEDI:
            self._update_status("дополнение отключено: не найден jedi")

    def _on_escape(self, _event=None):
        self._hide_popup()
        self._hide_signature()
        return "break"

    # ------------------------------------------------------------------ build
    def _build_toolbar(self) -> None:
        bar = ttk.Frame(self, padding=(8, 6))
        bar.pack(fill="x")
        ttk.Button(bar, text="Открыть…", command=self._on_open).pack(side="left")
        self.save_button = ttk.Button(bar, text="Сохранить", command=self._on_save)
        self.save_button.pack(side="left", padx=(6, 0))
        self.signature_button = ttk.Button(
            bar, text="Сигнатура (F2)", command=self._force_signature
        )
        self.signature_button.pack(side="left", padx=(6, 0))
        self.path_var = tk.StringVar(value=str(self.path) if self.path else "—")
        ttk.Label(bar, textvariable=self.path_var, foreground="#7c8391").pack(
            side="left", padx=(12, 0)
        )

    def _build_banner(self) -> None:
        self.banner_var = tk.StringVar(value="")
        self.banner = ttk.Label(self, textvariable=self.banner_var, foreground="#c0392b")
        self.banner.pack(fill="x", padx=8)

    def _build_editor(self) -> None:
        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True, padx=8, pady=(4, 0))

        self.gutter = tk.Text(
            frame,
            width=4,
            padx=4,
            takefocus=0,
            border=0,
            background=GUTTER_BG,
            foreground=GUTTER_FG,
            font=("Consolas", 11),
            state="disabled",
        )
        self.gutter.pack(side="left", fill="y")

        self.scrollbar = ttk.Scrollbar(frame, orient="vertical")
        self.scrollbar.pack(side="right", fill="y")

        self.text = tk.Text(
            frame,
            wrap="none",
            undo=True,
            font=("Consolas", 11),
            background=BG,
            foreground=FG,
            insertbackground=FG,
            selectbackground="#44475a",
            border=0,
            padx=6,
            pady=4,
            yscrollcommand=self._on_text_scroll,
        )
        self.text.pack(side="left", fill="both", expand=True)
        self.scrollbar.configure(command=self.text.yview)

        self.text.tag_configure("current_line", background="#2b2d3a")
        for name, color in TAGS.items():
            self.text.tag_configure(name, foreground=color)

        self.text.bind("<KeyRelease>", self._on_key)
        self.text.bind("<ButtonRelease-1>", self._on_click_moved)
        self.text.bind("<<Modified>>", self._on_modified)
        self.text.bind("<Tab>", self._on_tab)
        # Как в IDE: движение и удаление по словам, а не по пробелам.
        self.text.bind("<Control-Left>", lambda _e: self._move_word(-1, False))
        self.text.bind("<Control-Right>", lambda _e: self._move_word(1, False))
        self.text.bind("<Control-Shift-Left>", lambda _e: self._move_word(-1, True))
        self.text.bind("<Control-Shift-Right>", lambda _e: self._move_word(1, True))
        self.text.bind("<Control-BackSpace>", lambda _e: self._delete_word(-1))
        self.text.bind("<Control-Delete>", lambda _e: self._delete_word(1))
        # Ctrl+C/V/X/A по коду клавиши: не зависит от раскладки (в русской Tk не видит keysym).
        self.text.bind("<Control-KeyPress>", self._on_ctrl_key)

    def _build_status(self) -> None:
        bar = ttk.Frame(self, padding=(8, 4))
        bar.pack(fill="x")
        self.status_var = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self.status_var, foreground="#7f8c8d").pack(side="left")
        self.pos_var = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self.pos_var, foreground="#7f8c8d").pack(side="right")

    # ------------------------------------------------------------------ файлы
    def load_file(self) -> None:
        if self.path is None:
            return
        try:
            content = Path(self.path).read_text(encoding="utf-8")
        except OSError as error:
            messagebox.showerror("Редактор", f"Не удалось открыть файл:\n{error}", parent=self)
            return
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.dirty = False
        self.path_var.set(str(self.path))
        self.text.edit_modified(False)
        self._highlight()
        self._update_gutter()
        self._refresh_lock()

    def _on_open(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="Открыть модуль",
            initialdir=str(self.path.parent) if self.path else None,
            filetypes=(("Python-модуль", "*.py"), ("Все файлы", "*.*")),
        )
        if not path:
            return
        self.path = Path(path)
        self.load_file()
        self._update_status("открыт")

    def _on_save(self, _event=None):
        if not self._can_edit():
            self._update_status("сессия запущена — остановите её перед сохранением")
            return "break"
        if self.path is None:
            path = filedialog.asksaveasfilename(
                parent=self,
                title="Сохранить модуль как",
                defaultextension=".py",
                filetypes=(("Python-модуль", "*.py"),),
            )
            if not path:
                return "break"
            self.path = Path(path)
            self.path_var.set(str(self.path))

        content = self.text.get("1.0", "end-1c")
        try:
            self._write_file(Path(self.path), content)
        except PermissionError:
            self._update_status("нет прав на запись — предлагаю сохранить копию")
            self._save_copy(content)
            return "break"
        except OSError as error:
            messagebox.showerror("Редактор", f"Не удалось сохранить:\n{error}", parent=self)
            return "break"
        self.dirty = False
        self.text.edit_modified(False)
        self._update_status(f"сохранено: {self.path.name}")
        return "break"

    def _write_file(self, path: Path, content: str) -> None:
        path.write_text(content, encoding="utf-8")

    def _save_copy(self, content: str) -> None:
        """Запасной путь: прав на исходный файл нет — предлагаем сохранить рядом/в профиль."""
        messagebox.showwarning(
            "Редактор",
            f"Нет прав на запись в файл:\n{self.path}\n\n"
            "Такое бывает, если программа запущена из ограниченной среды.\n"
            "Можно сохранить копию в другое место.",
            parent=self,
        )
        target = filedialog.asksaveasfilename(
            parent=self,
            title="Сохранить копию модуля",
            initialdir=str(Path.home()),
            initialfile=(self.path.name if self.path else "module.py"),
            defaultextension=".py",
            filetypes=(("Python-модуль", "*.py"), ("Все файлы", "*.*")),
        )
        if not target:
            return
        self.path = Path(target)
        self.path_var.set(str(self.path))
        try:
            self._write_file(self.path, content)
        except OSError as error:
            messagebox.showerror("Редактор", f"Не удалось сохранить:\n{error}", parent=self)
            return
        self.dirty = False
        self.text.edit_modified(False)
        self._update_status(f"сохранено как: {self.path.name}")

    # --------------------------------------------------------------- блокировка
    def _is_active_module(self) -> bool:
        if self.path is None:
            return False
        active = getattr(self.engine, "user_module_path", None)
        return bool(active) and Path(active).resolve() == Path(self.path).resolve()

    def _can_edit(self) -> bool:
        return not (getattr(self.engine, "started", False) and self._is_active_module())

    def _refresh_lock(self) -> None:
        locked = not self._can_edit()
        self.save_button.configure(state="disabled" if locked else "normal")
        if locked:
            self.banner_var.set("Сессия запущена: правка и сохранение закрыты. Остановите её (Stop).")
        else:
            self.banner_var.set("")

    # ------------------------------------------------------------- подсветка
    def _on_modified(self, _event=None) -> None:
        if self.text.edit_modified():
            self.dirty = True
            self.text.edit_modified(False)
            self._update_gutter()
        self._schedule_highlight()

    def _on_key(self, event=None):
        self._update_position()
        if event is not None and event.keysym in ("Return", "BackSpace", "Delete"):
            self._update_gutter()
        self._schedule_highlight()
        self._schedule_signature()
        return None

    def _on_click_moved(self, _event=None):
        self._schedule_highlight()
        self._schedule_signature()
        return None

    def _offset(self, index: str) -> int:
        return len(self.text.get("1.0", index))

    def _index(self, offset: int) -> str:
        return self.text.index(f"1.0+{offset}c")

    # ------------------------------------------------ движение по словам
    @staticmethod
    def _char_kind(char: str) -> str:
        if char.isalnum() or char == "_":
            return "word"
        if char.isspace():
            return "space"
        return "punct"

    def word_target(self, content: str, position: int, direction: int) -> int:
        """Куда прыгнуть от позиции, как в IDE: к краю слова, знаки и пробелы пропускаем."""
        size = len(content)
        position = max(0, min(size, position))

        def is_word(char: str) -> bool:
            return char.isalnum() or char == "_"

        if direction < 0:
            index = position
            # влево: пропускаем пробелы и пунктуацию, затем само слово
            while index > 0 and not is_word(content[index - 1]):
                index -= 1
            while index > 0 and is_word(content[index - 1]):
                index -= 1
            return index

        index = position
        while index < size and content[index].isspace():
            index += 1
        if index >= size:
            return size
        if is_word(content[index]):
            while index < size and is_word(content[index]):
                index += 1
        else:
            while index < size and not is_word(content[index]) and not content[index].isspace():
                index += 1
        return index

    def _move_word(self, direction: int, extend: bool):
        text = self.text
        content = text.get("1.0", "end-1c")
        position = self._offset("insert")
        target = self.word_target(content, position, direction)
        target_index = self._index(target)
        if extend:
            ranges = text.tag_ranges("sel")
            anchor = str(ranges[0]) if ranges else text.index("insert")
            text.tag_remove("sel", "1.0", "end")
            if self._offset(anchor) <= target:
                text.tag_add("sel", anchor, target_index)
            else:
                text.tag_add("sel", target_index, anchor)
        else:
            text.tag_remove("sel", "1.0", "end")
        text.mark_set("insert", target_index)
        text.see("insert")
        return "break"

    def _delete_word(self, direction: int):
        text = self.text
        content = text.get("1.0", "end-1c")
        position = self._offset("insert")
        target = self.word_target(content, position, direction)
        start, end = (target, position) if direction < 0 else (position, target)
        text.delete(self._index(start), self._index(end))
        self._update_gutter()
        return "break"

    # ------------------------------------------------------------- сигнатуры
    def _maybe_show_signature(self) -> None:
        """Подсказка по контексту: внутри вызова показываем, вне — прячем."""
        self._refresh_signature()

    def _schedule_signature(self) -> None:
        job = getattr(self, "_signature_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self._signature_job = self.after(120, self._refresh_signature)

    def _refresh_signature(self) -> None:
        self._signature_job = None
        if not self._can_edit():
            return
        text = self._signature_for_cursor()
        if text:
            self._show_signature(text)
        else:
            self._hide_signature()

    def _signature_for_cursor(self) -> str:
        line = int(self.text.index("insert").split(".")[0])
        column = int(self.text.index("insert").split(".")[1])
        source = self.text.get("1.0", "end-1c")
        return self.signature_text(source, line, column)

    def _force_signature(self, _event=None):
        """F2 / Ctrl+Shift+Space / кнопка — показать подсказку принудительно."""
        self._show_signature()
        return "break"

    def signature_text(self, source: str, line: int, column: int) -> str:
        """Строка подсказки вида «init(self, app) -> None» для позиции курсора."""
        if JEDI:
            try:
                script = jedi.Script(source, path=str(self.path) if self.path else None)
                signatures = script.get_signatures(line=line, column=column)
            except Exception:  # noqa: BLE001
                signatures = []
            if signatures:
                return signatures[0].to_string()
        return self.fallback_signature(source, line, column)

    @staticmethod
    def _line_offset(source: str, line: int, column: int) -> int:
        parts = source.split("\n")
        return sum(len(part) + 1 for part in parts[: max(0, line - 1)]) + column

    @staticmethod
    def _owner_kind(name: str) -> str:
        lowered = name.lower()
        if lowered.endswith("app"):
            return "app"
        if lowered.endswith("coyote"):
            return "coyote"
        if lowered.startswith("paw"):
            return "pawprint"
        return ""

    def fallback_signature(self, source: str, line: int, column: int) -> str:
        """Подсказка по своей таблице: работает и без выведенного типа `app`."""
        tail = source[: self._line_offset(source, line, column)]
        match = re.search(r"([A-Za-z_]\w*)\.([A-Za-z_]\w*)\s*\([^()]*$", tail)
        if match:
            owner, method = match.group(1), match.group(2)
            for key in (f"{owner}.{method}", f"{self._owner_kind(owner)}.{method}", method):
                if key in API_SIGNATURES:
                    return API_SIGNATURES[key]
            return ""
        match = re.search(r"([A-Za-z_]\w*)\s*\([^()]*$", tail)
        if match:
            return API_SIGNATURES.get(match.group(1), "")
        return ""

    def _show_signature(self, text: str | None = None) -> None:
        if not self._can_edit():
            return
        if text is None:
            text = self._signature_for_cursor()
        if not text:
            self._hide_signature()
            return
        self._signature_var.set(text)
        self._place_signature()

    def _place_signature(self) -> None:
        if self._signature is None:
            popup = tk.Toplevel(self)
            popup.wm_overrideredirect(True)
            popup.attributes("-topmost", True)
            label = tk.Label(
                popup,
                textvariable=self._signature_var,
                background="#252832",
                foreground="#d7dae0",
                font=("Consolas", 10),
                padx=8,
                pady=3,
                borderwidth=1,
                relief="solid",
            )
            label.pack()
            self._signature = popup
        bbox = self.text.bbox("insert")
        if bbox is None:
            return
        x = self.text.winfo_rootx() + bbox[0]
        y = self.text.winfo_rooty() + bbox[1] - 26
        self._signature.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _hide_signature(self) -> None:
        if self._signature is not None:
            self._signature.destroy()
            self._signature = None

    def _schedule_highlight(self) -> None:
        if getattr(self, "_highlight_job", None) is not None:
            self.after_cancel(self._highlight_job)
        self._highlight_job = self.after(120, self._highlight)

    def _highlight(self) -> None:
        self._highlight_job = None
        if not PYGMENTS:
            return
        for name in TAGS:
            self.text.tag_remove(name, "1.0", "end")
        content = self.text.get("1.0", "end-1c")
        index = "1.0"
        for token, value in lex(content, PythonLexer()):
            if not value:
                continue
            tag = _tag_for(token)
            end = self.text.index(f"{index}+{len(value)}c")
            if tag is not None:
                self.text.tag_add(tag, index, end)
            index = end

    def _update_gutter(self) -> None:
        lines = int(self.text.index("end-1c").split(".")[0])
        numbers = "\n".join(str(number) for number in range(1, lines + 1))
        self.gutter.configure(state="normal")
        self.gutter.delete("1.0", "end")
        self.gutter.insert("1.0", numbers)
        self.gutter.configure(state="disabled")
        self.gutter.yview_moveto(self.text.yview()[0])

    def _on_text_scroll(self, first: str, last: str) -> None:
        self.gutter.yview_moveto(first)
        self.scrollbar.set(first, last)

    # ------------------------------------------------------------ дополнение
    def _on_tab(self, _event=None):
        if self._popup is not None:
            self._apply_completion()
            return "break"
        self.text.insert("insert", "    ")
        return "break"

    # Коды виртуальных клавиш Windows: C, V, X, A.
    CTRL_ACTIONS = {67: "copy", 86: "paste", 88: "cut", 65: "selectall"}

    def _on_ctrl_key(self, event):
        """Копирование/вставка по коду клавиши, чтобы работало в любой раскладке."""
        action = self.CTRL_ACTIONS.get(getattr(event, "keycode", 0))
        if action is None:
            return None
        if action == "copy":
            self.text.event_generate("<<Copy>>")
        elif action == "cut":
            self.text.event_generate("<<Cut>>")
        elif action == "paste":
            self.text.event_generate("<<Paste>>")
        else:
            self.text.tag_add("sel", "1.0", "end-1c")
            self.text.mark_set("insert", "end-1c")
        return "break"

    def completion_names(self, source: str, line: int, column: int) -> list[str]:
        """Имена для автодополнения в позиции (line, column) — 1-based строка."""
        if JEDI:
            try:
                script = jedi.Script(source, path=str(self.path) if self.path else None)
                found = script.complete(line=line, column=column)
                names: list[str] = []
                for completion in found:
                    if completion.name and completion.name not in names:
                        names.append(completion.name)
                if names:
                    return names[:40]
            except Exception:  # noqa: BLE001 - джеди не должен ломать редактор
                pass

        prefix = self._current_word()
        return [name for name in FALLBACK_NAMES if name.startswith(prefix) and name != prefix][:40]

    def _current_word(self) -> str:
        line_start = self.text.index("insert linestart")
        before = self.text.get(line_start, "insert")
        word = ""
        for char in reversed(before):
            if char.isalnum() or char == "_":
                word = char + word
            else:
                break
        return word

    def _on_complete(self, _event=None):
        if not self._can_edit():
            self._update_status("сессия запущена — правка закрыта")
            return "break"
        line = int(self.text.index("insert").split(".")[0])
        column = int(self.text.index("insert").split(".")[1])
        source = self.text.get("1.0", "end-1c")
        names = self.completion_names(source, line, column)
        if not names:
            self._update_status("подсказок нет")
            return "break"
        self._show_popup(names)
        return "break"

    def _show_popup(self, names: list[str]) -> None:
        self._hide_popup()
        popup = tk.Toplevel(self)
        popup.wm_overrideredirect(True)
        popup.attributes("-topmost", True)
        listbox = tk.Listbox(
            popup,
            height=min(10, len(names)),
            width=32,
            font=("Consolas", 10),
            activestyle="none",
        )
        for name in names:
            listbox.insert("end", name)
        listbox.selection_set(0)
        listbox.pack()

        bbox = self.text.bbox("insert")
        if bbox is not None:
            x = self.text.winfo_rootx() + bbox[0]
            y = self.text.winfo_rooty() + bbox[1] + bbox[3]
            popup.geometry(f"+{x}+{y}")

        listbox.bind("<Double-Button-1>", lambda _e: self._apply_completion())
        listbox.bind("<Return>", lambda _e: self._apply_completion())
        listbox.bind("<Tab>", lambda _e: self._apply_completion())
        listbox.bind("<Escape>", lambda _e: self._hide_popup())
        self.bind("<Down>", lambda _e: self._move_selection(1), add="+")
        self.bind("<Up>", lambda _e: self._move_selection(-1), add="+")

        self._popup = popup
        self._popup_list = listbox
        listbox.focus_set()

    def _move_selection(self, delta: int):
        if self._popup_list is None:
            return None
        size = self._popup_list.size()
        if size == 0:
            return None
        current = self._popup_list.curselection()
        index = (current[0] if current else 0) + delta
        index = max(0, min(size - 1, index))
        self._popup_list.selection_clear(0, "end")
        self._popup_list.selection_set(index)
        self._popup_list.see(index)
        return "break"

    def _apply_completion(self):
        if self._popup_list is None:
            return None
        selection = self._popup_list.curselection()
        if not selection:
            self._hide_popup()
            return None
        name = self._popup_list.get(selection[0])
        prefix = self._current_word()
        if prefix:
            self.text.delete(f"insert-{len(prefix)}c", "insert")
        self.text.insert("insert", name)
        self._hide_popup()
        self._update_position()
        return "break"

    def _hide_popup(self) -> None:
        if self._popup is not None:
            self._popup.destroy()
            self._popup = None
            self._popup_list = None
            self.text.focus_set()

    # ----------------------------------------------------------------- статус
    def _update_status(self, message: str) -> None:
        suffix = " • не сохранено" if self.dirty else ""
        self.status_var.set(message + suffix)

    def _update_position(self) -> None:
        line, column = self.text.index("insert").split(".")
        self.pos_var.set(f"стр {line}, колб {int(column) + 1}")
