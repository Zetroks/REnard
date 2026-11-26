"""Общие виджеты интерфейса: LCD-счётчик и палитра для него."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

LCD_BG = "#0d1b0d"
LCD_FG = "#57ff57"
LCD_AMBER = "#ffb000"


class LogView(ttk.Frame):
    """Прокручиваемое окно лога: то, что раньше уходило в консоль."""

    def __init__(self, parent, height: int = 8) -> None:
        super().__init__(parent)
        self.text = tk.Text(
            self,
            height=height,
            wrap="none",
            bg="#0b0d10",
            fg="#b9c2cc",
            insertbackground="#b9c2cc",
            relief="flat",
            font=("Consolas", 9),
            state="disabled",
        )
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        # Копирование лога: правый клик и Ctrl+C / Ctrl+A.
        self._menu = tk.Menu(self, tearoff=0)
        self._menu.add_command(label="Copy selection", command=self.copy_selection)
        self._menu.add_command(label="Copy all", command=self.copy_all)
        self._menu.add_separator()
        self._menu.add_command(label="Clear", command=self.clear)
        self.text.bind("<Button-3>", self._show_menu)
        self.text.bind("<Control-c>", self._on_copy_event)
        self.text.bind("<Control-C>", self._on_copy_event)
        self.text.bind("<Control-a>", self._on_select_all)
        self.text.bind("<Control-A>", self._on_select_all)

    # ------------------------------------------------------------- копирование
    def selected_text(self) -> str:
        try:
            return self.text.get("sel.first", "sel.last")
        except tk.TclError:
            return ""

    def copy_selection(self) -> str:
        text = self.selected_text()
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)
        return text

    def copy_all(self) -> str:
        text = self.text.get("1.0", "end-1c")
        self.clipboard_clear()
        self.clipboard_append(text)
        return text

    def clear(self) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")

    def _on_copy_event(self, _event=None):
        self.copy_selection()
        return "break"

    def _on_select_all(self, _event=None):
        self.text.tag_add("sel", "1.0", "end-1c")
        return "break"

    def _show_menu(self, event) -> None:
        try:
            self._menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._menu.grab_release()

    def set_lines(self, lines: list[str]) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        if lines:
            self.text.insert("end", "\n".join(lines))
        self.text.configure(state="disabled")
        self.text.see("end")

    def append(self, line: str) -> None:
        self.text.configure(state="normal")
        if self.text.get("1.0", "end-1c"):
            self.text.insert("end", "\n" + line)
        else:
            self.text.insert("end", line)
        self.text.configure(state="disabled")
        self.text.see("end")


def bind_wheel(widget, on_step, step: float = 1.0) -> None:
    """Колесо мыши по виджету: `on_step` получает приращение в единицах значения.

    Windows/macOS присылают `<MouseWheel>` с delta, кратной 120 (одно деление),
    Linux — `<Button-4>` / `<Button-5>`. Возвращаем "break", чтобы прокрутка не
    уходила дальше в Canvas/список.
    """

    def handle_mousewheel(event):
        delta = getattr(event, "delta", 0)
        if not delta:
            return None
        on_step((delta / 120.0) * step)
        return "break"

    widget.bind("<MouseWheel>", handle_mousewheel, add="+")
    widget.bind("<Button-4>", lambda _event: (on_step(step), "break")[1], add="+")
    widget.bind("<Button-5>", lambda _event: (on_step(-step), "break")[1], add="+")


class LcdSpinbox(ttk.Frame):
    """Большое «LCD»-число с кнопками − / + и реакцией на колесо мыши."""

    def __init__(
        self,
        parent,
        value: int = 0,
        minimum: int = 0,
        maximum: int = 200,
        step: int = 1,
        command=None,
        digits: int = 3,
        font=("Consolas", 22, "bold"),
        fg: str = LCD_FG,
    ) -> None:
        super().__init__(parent)
        self.minimum = minimum
        self.maximum = maximum
        self.step = step
        self.command = command
        self.digits = digits
        self._value = self._clamp(value)
        self._normal_fg = fg

        self.minus_button = ttk.Button(
            self, text="−", width=2, takefocus=False, command=lambda: self._nudge(-self.step)
        )
        self.display = tk.Label(
            self,
            text=self._format(),
            bg=LCD_BG,
            fg=fg,
            font=font,
            width=digits,
            anchor="center",
            relief="sunken",
            bd=2,
            padx=2,
        )
        self.plus_button = ttk.Button(
            self, text="+", width=2, takefocus=False, command=lambda: self._nudge(self.step)
        )
        self.minus_button.pack(side="left")
        self.display.pack(side="left", padx=3)
        self.plus_button.pack(side="left")

        # Колесо мыши над любым элементом счётчика.
        for widget in (self, self.display, self.minus_button, self.plus_button):
            widget.bind("<MouseWheel>", self._on_wheel)

    # ------------------------------------------------------------- behaviour
    def _clamp(self, value: int) -> int:
        try:
            return max(self.minimum, min(self.maximum, int(value)))
        except (TypeError, ValueError):
            return self.minimum

    def _format(self) -> str:
        return f"{self._value:0{self.digits}d}"

    def get(self) -> int:
        return self._value

    def set(self, value: int, notify: bool = False) -> None:
        value = self._clamp(value)
        changed = value != self._value
        self._value = value
        if changed or self.display.cget("text") != self._format():
            self.display.configure(text=self._format())
        if changed and notify and self.command is not None:
            self.command(self._value)

    def set_warning(self, enabled: bool) -> None:
        """Подсветить значение как «вне обычного диапазона»."""
        color = "#ff5555" if enabled else self._normal_fg
        if self.display.cget("fg") != color:
            self.display.configure(fg=color)

    def _nudge(self, delta: int) -> None:
        self.set(self._value + delta, notify=True)

    def _on_wheel(self, event) -> str:
        delta = getattr(event, "delta", 0)
        steps = int(delta / 120) if delta else 0
        if steps == 0:
            steps = 1 if delta > 0 else -1
        self.set(self._value + steps * self.step, notify=True)
        return "break"
