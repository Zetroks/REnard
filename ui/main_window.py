import colorsys
import tkinter as tk
from collections import deque
from pathlib import Path
from tkinter import filedialog, ttk

from engine import Engine, RawFrame
from engine.paths import project_root
from .widgets import LCD_AMBER, LCD_BG, LCD_FG, LcdSpinbox, LogView


# Цвета основного индикатора PawPrint по протоколу (0x00-0x07).
PAWPRINT_COLORS = {
    0x00: "#2b2b2b",  # выключен
    0x01: "#e1b12c",  # жёлтый
    0x02: "#e84118",  # красный
    0x03: "#8e44ad",  # фиолетовый
    0x04: "#2980b9",  # синий
    0x05: "#00a8a8",  # голубой
    0x06: "#27ae60",  # зелёный
    0x07: "#ecf0f1",  # белый
}
PAWPRINT_OFF_COLOR = PAWPRINT_COLORS[0x00]
BUTTON_PRESSED_COLOR = "#2ecc71"
BUTTON_IDLE_COLOR = "#7f8c8d"
ANGLE_COLORS = ("#e74c3c", "#2ecc71", "#3498db")  # X, Y, Z


# Тёмная палитра приложения.
DARK = {
    "bg": "#14161b",
    "panel": "#1b1e25",
    "field": "#0f1116",
    "button": "#262a33",
    "button_active": "#333a47",
    "border": "#2e333d",
    "fg": "#d7dae0",
    "muted": "#7c8391",
    "danger": "#c0392b",
}


def apply_dark_theme(root) -> ttk.Style:
    """Единая тёмная тема для ttk и обычных tk-виджетов."""
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(
        ".",
        background=DARK["bg"],
        foreground=DARK["fg"],
        fieldbackground=DARK["field"],
        bordercolor=DARK["border"],
        darkcolor=DARK["panel"],
        lightcolor=DARK["panel"],
        troughcolor=DARK["field"],
        selectbackground=DARK["button_active"],
        selectforeground=DARK["fg"],
        font=("Segoe UI", 10),
    )
    style.configure("TFrame", background=DARK["bg"])
    style.configure("TLabel", background=DARK["bg"], foreground=DARK["fg"])
    style.configure(
        "TButton",
        background=DARK["button"],
        foreground=DARK["fg"],
        borderwidth=0,
        focusthickness=0,
        padding=(11, 6),
    )
    style.map(
        "TButton",
        background=[("active", DARK["button_active"]), ("disabled", DARK["panel"])],
        foreground=[("disabled", DARK["muted"])],
    )
    style.configure(
        "TEntry", fieldbackground=DARK["field"], foreground=DARK["fg"], insertcolor=DARK["fg"]
    )
    style.configure(
        "TSpinbox",
        fieldbackground=DARK["field"],
        foreground=DARK["fg"],
        arrowcolor=DARK["fg"],
        insertcolor=DARK["fg"],
    )
    style.configure("TCheckbutton", background=DARK["bg"], foreground=DARK["fg"])
    style.configure("TRadiobutton", background=DARK["bg"], foreground=DARK["fg"])
    style.configure("TScrollbar", background=DARK["panel"], troughcolor=DARK["field"], borderwidth=0)
    style.configure("TLabelframe", background=DARK["bg"], bordercolor=DARK["border"])
    style.configure("TLabelframe.Label", background=DARK["bg"], foreground=DARK["muted"])
    style.configure("TPanedwindow", background=DARK["bg"])
    try:
        root.configure(bg=DARK["bg"])
    except tk.TclError:
        pass
    return style

# Плечевые огни PawPrint: 0 — выключить, далее палитра протокола.
LED_PALETTE = {
    0x00: ("off", "#141414"),
    0x01: ("yellow", "#e1b12c"),
    0x02: ("red", "#e84118"),
    0x03: ("purple", "#8e44ad"),
    0x04: ("blue", "#2980b9"),
    0x05: ("cyan", "#00a8a8"),
    0x06: ("green", "#27ae60"),
    0x07: ("white", "#ecf0f1"),
}


def frequency_color(value: int) -> str:
    """Цвет частоты: 10 (100 Гц) — красный, 240 (~1 Гц) — зелёный."""
    value = max(10, min(240, value))
    ratio = (value - 10) / 230
    red, green, blue = colorsys.hsv_to_rgb(ratio / 3, 0.85, 0.95)
    return f"#{int(red * 255):02x}{int(green * 255):02x}{int(blue * 255):02x}"


class PulseScope(tk.Canvas):
    """Дорожка выхода: высота столбика — интенсивность импульса, цвет — частота."""

    def __init__(self, parent, width: int = 96, height: int = 54, bars: int = 48) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            bg="#0f1216",
            highlightthickness=1,
            highlightbackground="#3a3f45",
            bd=0,
        )
        self._width = width
        self._height = height
        self._bars: deque[tuple[int, int]] = deque(maxlen=bars)
        self.bind("<Configure>", lambda _event: self._redraw())

    def push(self, pairs) -> None:
        """Добавляет 4 пары (частота, интенсивность) из очередного кадра B0."""
        for frequency, intensity in pairs:
            level = intensity if 0 <= intensity <= 100 else 0
            self._bars.append((frequency, level))
        self._redraw()

    def clear(self) -> None:
        if self._bars:
            self._bars.clear()
            self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        if not self._bars:
            return
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 1 or height <= 1:  # ещё не отображён
            width, height = self._width, self._height
        slot = width / self._bars.maxlen
        base_y = height - 1
        for index, (frequency, level) in enumerate(self._bars):
            if level <= 0:
                continue
            x = width - (len(self._bars) - index) * slot
            bar_height = max(1.0, (level / 100) * (height - 2))
            self.create_rectangle(
                x,
                base_y - bar_height,
                x + max(1.0, slot - 0.6),
                base_y,
                fill=frequency_color(frequency),
                outline="",
            )


class ColorButton(tk.Canvas):
    """Квадратик текущего цвета плечевых огней; клик открывает палитру."""

    def __init__(self, parent, color: int = 0, command=None, size: int = 18) -> None:
        super().__init__(
            parent,
            width=size,
            height=size,
            bg=DARK["panel"],
            highlightthickness=1,
            highlightbackground=DARK["border"],
            bd=0,
            cursor="hand2",
        )
        self._color = color if color in LED_PALETTE else 0
        self.command = command
        self._rect = self.create_rectangle(
            1, 1, size - 1, size - 1, outline="", fill=LED_PALETTE[self._color][1]
        )
        self.bind("<Button-1>", self._open_palette)

    def get(self) -> int:
        return self._color

    def set(self, color: int, notify: bool = False) -> None:
        color = color if color in LED_PALETTE else 0
        changed = color != self._color
        self._color = color
        self.itemconfigure(self._rect, fill=LED_PALETTE[color][1])
        if changed and notify and self.command is not None:
            self.command(color)

    def _open_palette(self, event) -> None:
        menu = tk.Menu(self, tearoff=0)
        for value, (name, hex_color) in LED_PALETTE.items():
            menu.add_command(
                label=f"●  {name}",
                foreground=hex_color,
                command=lambda v=value: self.set(v, notify=True),
            )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()


class CollapsibleSection(ttk.Frame):
    """Кнопка-заголовок, раскрывающая/скрывающая своё тело."""

    def __init__(self, parent, title: str, expanded: bool = False) -> None:
        super().__init__(parent)
        self._title = title
        self._expanded = False
        self.header = ttk.Button(self, text=self._header_text(), command=self.toggle, takefocus=False)
        self.header.pack(fill="x")
        self.body = ttk.Frame(self, padding=(6, 4, 0, 0))
        if expanded:
            self.expand()

    def _header_text(self) -> str:
        return f"{'▾' if self._expanded else '▸'} {self._title}"

    def toggle(self) -> None:
        if self._expanded:
            self.collapse()
        else:
            self.expand()

    def expand(self) -> None:
        self._expanded = True
        self.header.configure(text=self._header_text())
        self.body.pack(fill="x")

    def collapse(self) -> None:
        self._expanded = False
        self.header.configure(text=self._header_text())
        self.body.pack_forget()


class CoyotePanel(ttk.Frame):
    """Левая панель: Coyote 3.0 — интенсивность, лимиты, тест импульсов, STOP."""

    def __init__(self, parent, engine: Engine) -> None:
        super().__init__(parent, padding=10)
        self.engine = engine

        header = ttk.Frame(self)
        header.pack(fill="x")
        ttk.Label(header, text="COYOTE 3.0", font=("Segoe UI", 13, "bold")).pack(side="left")
        self.battery_var = tk.StringVar(value="battery: —")
        ttk.Label(header, textvariable=self.battery_var).pack(side="right")

        self.status_var = tk.StringVar(value="not connected")
        ttk.Label(self, textvariable=self.status_var, foreground=DARK["muted"]).pack(anchor="w")

        # STOP — сразу под заголовком, чтобы был под рукой.
        self.stop_button = tk.Button(
            self,
            text="STOP",
            bg="#c0392b",
            fg="white",
            activebackground="#e74c3c",
            activeforeground="white",
            font=("Segoe UI", 16, "bold"),
            relief="flat",
            command=self.engine.disable_coyote_output,
        )
        self.stop_button.pack(fill="x", pady=(8, 0), ipady=6)

        # Интенсивность каналов — большие LCD-счётчики + дорожка выхода.
        self.strength_a, self.scope_a = self._strength_row("A")
        self.strength_b, self.scope_b = self._strength_row("B")
        self._scope_seq = -1

        self._build_limits()
        self._build_pulse_test()

        self.refresh()

    # ------------------------------------------------------------------ build
    def _strength_row(self, channel: str) -> tuple[LcdSpinbox, PulseScope]:
        row = ttk.Frame(self)
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text=channel, width=2, font=("Segoe UI", 12, "bold")).pack(side="left")
        spin = LcdSpinbox(
            row,
            value=0,
            minimum=0,
            maximum=200,
            step=1,
            command=lambda value, ch=channel: self.engine.set_coyote_strength(ch, value),
        )
        spin.pack(side="left", padx=(8, 0))
        scope = PulseScope(row, width=120, height=54)
        scope.pack(side="left", fill="both", expand=True, padx=(10, 0))
        return spin, scope

    def _build_limits(self) -> None:
        section = self.limits_section = CollapsibleSection(
            self, "Soft limits and balances", expanded=True
        )
        section.pack(fill="x", pady=(10, 0))

        self.soft_a_var = tk.IntVar(value=200)
        self.soft_b_var = tk.IntVar(value=200)
        self.freq_a_var = tk.IntVar(value=0)
        self.freq_b_var = tk.IntVar(value=0)
        self.int_a_var = tk.IntVar(value=0)
        self.int_b_var = tk.IntVar(value=0)

        grid = ttk.Frame(section.body)
        grid.pack(fill="x")
        ttk.Label(grid, text="A", width=4).grid(row=0, column=2)
        ttk.Label(grid, text="B", width=4).grid(row=0, column=3)

        rows = (
            ("soft limit", 0, 200, self.soft_a_var, self.soft_b_var, "soft_limit"),
            ("freq bal", 0, 255, self.freq_a_var, self.freq_b_var, "freq"),
            ("int bal", 0, 255, self.int_a_var, self.int_b_var, "int"),
        )
        for index, (title, low, high, var_a, var_b, kind) in enumerate(rows, start=1):
            ttk.Label(grid, text=title).grid(row=index, column=0, sticky="w", pady=2)
            for column, variable, channel in ((2, var_a, "A"), (3, var_b, "B")):
                spin = ttk.Spinbox(grid, from_=low, to=high, width=5, textvariable=variable)
                spin.grid(row=index, column=column, padx=2, pady=2)
                spin.configure(
                    command=lambda v=variable, k=kind, ch=channel: self._apply_limit(k, ch, v)
                )
                spin.bind(
                    "<Return>", lambda _e, v=variable, k=kind, ch=channel: self._apply_limit(k, ch, v)
                )
                spin.bind(
                    "<FocusOut>",
                    lambda _e, v=variable, k=kind, ch=channel: self._apply_limit(k, ch, v),
                )

    def _build_pulse_test(self) -> None:
        section = self.pulse_section = CollapsibleSection(
            self, "Pulse test: 4 pairs × 25 ms (B0)", expanded=False
        )
        section.pack(fill="x", pady=(6, 0))
        body = section.body

        self.pulse_channel = tk.StringVar(value="A")
        channel_row = ttk.Frame(body)
        channel_row.pack(fill="x")
        ttk.Label(channel_row, text="channel:").pack(side="left")
        for channel in ("A", "B"):
            ttk.Radiobutton(
                channel_row, text=channel, value=channel, variable=self.pulse_channel
            ).pack(side="left", padx=(6, 0))

        hint = (
            "frequency is the period in ms, not Hz: 10 = 100 Hz · 20 = 50 Hz · "
            "100 = 10 Hz · 240 ≈ 1 Hz\n"
            "spec range is 10…240; 1…255 allowed for experiments — red = out of spec\n"
            "intensity is 0…100, perceived strength (not volts)\n"
            "4 pairs × 25 ms = one 100 ms output window"
        )
        ttk.Label(
            body,
            text=hint,
            foreground="#7f8c8d",
            justify="left",
            wraplength=340,
        ).pack(anchor="w", pady=(4, 4))
        self.pulse_freq: list[LcdSpinbox] = []
        self.pulse_int: list[LcdSpinbox] = []
        for index in range(4):
            row = ttk.Frame(body)
            row.pack(fill="x", pady=1)
            ttk.Label(row, text=f"#{index + 1}", width=3).pack(side="left")
            freq = LcdSpinbox(
                row,
                value=10,
                minimum=1,
                maximum=255,
                digits=3,
                font=("Consolas", 14, "bold"),
                command=self._refresh_freq_marks,
            )
            freq.pack(side="left", padx=(0, 10))
            intensity = LcdSpinbox(
                row,
                value=0,
                minimum=0,
                maximum=100,
                digits=3,
                font=("Consolas", 14, "bold"),
                fg=LCD_AMBER,
            )
            intensity.pack(side="left")
            self.pulse_freq.append(freq)
            self.pulse_int.append(intensity)

        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(6, 0))
        self.send_button = ttk.Button(buttons, text="Send", command=self._send_pulse)
        self.send_button.pack(side="left")
        self.stop_pulses_button = ttk.Button(
            buttons, text="Stop pulses", command=self.engine.stop_coyote_pulse
        )
        self.stop_pulses_button.pack(side="left", padx=6)

    # ----------------------------------------------------------------- actions
    def _apply_limit(self, kind: str, channel: str, variable: tk.IntVar) -> None:
        try:
            value = int(variable.get())
        except (tk.TclError, ValueError):
            return
        if kind == "soft_limit":
            self.engine.set_coyote_soft_limit(channel, value)
        else:
            self.engine.set_coyote_balance(kind, channel, value)

    def _send_pulse(self) -> None:
        freqs = [widget.get() for widget in self.pulse_freq]
        ints = [widget.get() for widget in self.pulse_int]
        self._refresh_freq_marks()
        self.engine.start_coyote_pulse(self.pulse_channel.get(), freqs, ints)

    def _refresh_freq_marks(self, *_args) -> None:
        """Красным — значения вне документированного диапазона 10…240."""
        for widget in getattr(self, "pulse_freq", []):
            value = widget.get()
            widget.set_warning(value < 10 or value > 240)

    # ----------------------------------------------------------------- refresh
    def refresh(self) -> None:
        coyote = self.engine.coyote
        if coyote is None or not coyote.connected:
            self.battery_var.set("battery: —")
            self.strength_a.set(0)
            self.strength_b.set(0)
            self.refresh_scopes()
            return

        self.battery_var.set(
            f"battery: {coyote.battery if coyote.battery is not None else '—'}"
        )
        self.strength_a.maximum = coyote.soft_limit_a
        self.strength_b.maximum = coyote.soft_limit_b
        self.strength_a.set(coyote.intensity_a)
        self.strength_b.set(coyote.intensity_b)
        self._sync(self.soft_a_var, coyote.soft_limit_a)
        self._sync(self.soft_b_var, coyote.soft_limit_b)
        self._sync(self.freq_a_var, coyote.freq_balance_a)
        self._sync(self.freq_b_var, coyote.freq_balance_b)
        self._sync(self.int_a_var, coyote.int_balance_a)
        self._sync(self.int_b_var, coyote.int_balance_b)
        self.refresh_scopes()

    def refresh_scopes(self) -> None:
        """Тянет новые кадры B0 в дорожки. Вызывается часто, независимо от событий."""
        coyote = self.engine.coyote
        if coyote is None or not coyote.connected:
            if self._scope_seq != -1:
                self._scope_seq = -1
                self.scope_a.clear()
                self.scope_b.clear()
                self._refresh_stream_status()
            return
        if coyote.pulse_seq != self._scope_seq:
            self._scope_seq = coyote.pulse_seq
            self.scope_a.push(coyote.last_pulse_a)
            self.scope_b.push(coyote.last_pulse_b)
            self._refresh_stream_status()

    def _refresh_stream_status(self) -> None:
        coyote = self.engine.coyote
        if coyote is None or not coyote.connected:
            self.status_var.set("not connected")
            return
        address = coyote.descriptor.address if coyote.descriptor else ""
        text = f"connected {address}".strip()
        if getattr(coyote, "streaming", False) and coyote.intensity_a == 0 and coyote.intensity_b == 0:
            text += " · pulses active, level 0"
        self.status_var.set(text)

    @staticmethod
    def _sync(variable: tk.IntVar, value: int) -> None:
        try:
            if int(variable.get()) != value:
                variable.set(value)
        except (tk.TclError, ValueError):
            variable.set(value)


class PawPrintPanel(ttk.Frame):
    """Компактная панель PawPrint: цвет, кнопка, ускорение, напряжение, углы.

    Без заголовка, статуса, имени и адреса — только живые данные.
    Все значения моноширинным шрифтом фиксированной ширины, чтобы не скакали.
    """

    MONO = ("Consolas", 11, "bold")

    def __init__(self, parent, engine: Engine, key: str) -> None:
        super().__init__(parent, padding=(8, 4))
        self.engine = engine
        self.key = key
        self.device = engine.get_pawprint(key)

        row = ttk.Frame(self)
        row.pack(fill="x")

        # Цвет индикатора — маленький прямоугольник.
        self.color_canvas = tk.Canvas(
            row, width=18, height=18, highlightthickness=0, bd=0, bg=DARK["panel"]
        )
        self.color_canvas.pack(side="left", padx=(0, 10))
        self._swatch = self.color_canvas.create_rectangle(
            1, 1, 17, 17, outline="#555555", fill=PAWPRINT_OFF_COLOR
        )

        # Кнопка — галочка, цвет меняется по нажатию.
        self.button_label = ttk.Label(
            row, text="✓", font=("Segoe UI", 14, "bold"), foreground=BUTTON_IDLE_COLOR
        )
        self.button_label.pack(side="left", padx=(0, 14))

        # Ускорение — стрелка и значение.
        self.accel_label = ttk.Label(row, text=self._fmt_accel(None), font=self.MONO)
        self.accel_label.pack(side="left", padx=(0, 16))

        # Внешнее напряжение — молния и значение (0..210 -> 0.00..2.10 В).
        self.voltage_label = ttk.Label(row, text=self._fmt_voltage(None), font=self.MONO)
        self.voltage_label.pack(side="left")

        # Плечевые огни: цвет, второй цвет для мигания, скорость.
        self.led_color = 0
        self.led_color2 = 0
        self.led_speed = 1
        led_row = ttk.Frame(row)
        led_row.pack(side="right")
        self.speed_button = tk.Button(
            led_row,
            text="slow",
            font=("Segoe UI", 8),
            width=4,
            relief="flat",
            bg=DARK["button"],
            fg=DARK["fg"],
            activebackground=DARK["button_active"],
            activeforeground=DARK["fg"],
            command=self._toggle_speed,
        )
        self.speed_button.pack(side="right", padx=(4, 0))
        self.led_button2 = ColorButton(led_row, color=0, command=self._on_led2)
        self.led_button2.pack(side="right", padx=(4, 0))
        self.led_button = ColorButton(led_row, color=0, command=self._on_led1)
        self.led_button.pack(side="right")

        # Углы X/Y/Z — три числа в цветах RGB.
        angles = ttk.Frame(self)
        angles.pack(fill="x", pady=(2, 0))
        self.angle_labels: list[ttk.Label] = []
        for axis, color in zip("XYZ", ANGLE_COLORS):
            label = ttk.Label(
                angles, text=self._fmt_angle(axis, None), font=self.MONO, foreground=color
            )
            label.pack(side="left", padx=(0, 12))
            self.angle_labels.append(label)

        self._last_frame_count = 0
        self.refresh()

    # -------------------------------------------------------------- formatting
    @staticmethod
    def _fmt_accel(value: int | None) -> str:
        return "↑    —" if value is None else f"↑{value:5d}"

    @staticmethod
    def _fmt_voltage(value: int | None) -> str:
        return "⚡    — V" if value is None else f"⚡ {value * 0.01:0.2f} V"

    @staticmethod
    def _fmt_angle(axis: str, value: int | None) -> str:
        return f"{axis}    —" if value is None else f"{axis}{value:+5d}"

    # --------------------------------------------------------------- LED control
    def _on_led1(self, color: int) -> None:
        self.led_color = color
        self._apply_led()

    def _on_led2(self, color: int) -> None:
        self.led_color2 = color
        self._apply_led()

    def _toggle_speed(self) -> None:
        self.led_speed = 2 if self.led_speed == 1 else 1
        self.speed_button.configure(text="fast" if self.led_speed == 2 else "slow")
        self._apply_led()

    def _apply_led(self) -> None:
        device = self.engine.get_pawprint(self.key)
        if device is None:
            return
        if self.led_color != 0 and self.led_color2 != 0:
            # 0x70 <c1> <c2> <speed>: мигание двумя цветами
            device.set_led_blink(self.led_color, self.led_color2, self.led_speed)
        else:
            # 0x70 <color>: постоянный цвет (0 — выключить)
            device.set_led(self.led_color)

    # ------------------------------------------------------------------ render
    def _render_frame(self, frame: RawFrame | None) -> None:
        if frame is None:
            self.color_canvas.itemconfigure(self._swatch, fill=PAWPRINT_OFF_COLOR)
            self.button_label.configure(foreground=BUTTON_IDLE_COLOR)
            self.accel_label.configure(text=self._fmt_accel(None))
            self.voltage_label.configure(text=self._fmt_voltage(None))
            for axis, label in zip("XYZ", self.angle_labels):
                label.configure(text=self._fmt_angle(axis, None))
            return

        self.color_canvas.itemconfigure(
            self._swatch, fill=PAWPRINT_COLORS.get(frame.color, PAWPRINT_OFF_COLOR)
        )
        self.button_label.configure(
            foreground=BUTTON_PRESSED_COLOR if frame.button_pressed else BUTTON_IDLE_COLOR
        )
        self.accel_label.configure(text=self._fmt_accel(frame.acceleration))
        self.voltage_label.configure(text=self._fmt_voltage(frame.external_voltage))
        for axis, label, value in zip(
            "XYZ", self.angle_labels, (frame.angle_x, frame.angle_y, frame.angle_z)
        ):
            label.configure(text=self._fmt_angle(axis, value))

    def refresh(self) -> None:
        device = self.engine.get_pawprint(self.key)
        self.device = device
        frame = device.raw_frame if device is not None and device.connected else None
        self._render_frame(frame)
        self._last_frame_count = device.frame_count if device is not None else 0


class DGMainWindow(tk.Tk):
    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine
        self.title("REnard")
        self._apply_icon()
        self.geometry("1280x800")
        self.minsize(width=1000, height=600)
        self.watch_names: list[str] = [
            "coyote.strength_a",
            "coyote.strength_b",
        ]
        self.pawprint_panels: dict[str, PawPrintPanel] = {}
        apply_dark_theme(self)
        self._build()
        self._start_polling()
        self._start_event_pump()
        self._refresh_watches()

    # ------------------------------------------------------------------ layout
    def _apply_icon(self) -> None:
        """Иконка окна из assets/ (в exe — из бандла)."""
        try:
            from engine.paths import resource_path

            icon = resource_path("assets/icon.ico")
            if icon.is_file():
                self.iconbitmap(str(icon))
                return
            png = resource_path("assets/logo.png")
            if png.is_file():
                self._icon_image = tk.PhotoImage(file=str(png))
                self.iconphoto(True, self._icon_image)
        except Exception:  # noqa: BLE001 - иконка не критична
            pass

    def _build(self) -> None:
        paned = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True)

        left = ttk.Frame(paned, width=460)
        left.pack_propagate(False)
        right = ttk.Frame(paned)
        paned.add(left, weight=0)
        paned.add(right, weight=1)

        # Watches — слева под панелью Coyote, по умолчанию свёрнуты.
        self.watches_section = CollapsibleSection(left, "Watches", expanded=False)
        self.watches_section.pack(side="bottom", fill="x", padx=5, pady=(0, 5))

        self.coyote_panel = CoyotePanel(left, self.engine)
        self.coyote_panel.pack(fill="both", expand=True, padx=5, pady=5)

        # Лог — под панелями PawPrint: фиксированная высота, панели забирают остальное.
        log_frame = ttk.Frame(right)
        log_frame.pack(side="bottom", fill="x", padx=5, pady=(0, 5))
        ttk.Label(log_frame, text="Log", foreground="#7c8391").pack(anchor="w")
        self.log_view = LogView(log_frame, height=8)
        self.log_view.pack(fill="both", expand=True)
        self._log_version = 0

        self.pawprint_container = ttk.Frame(right)
        self.pawprint_container.pack(fill="both", expand=True, padx=5, pady=(5, 0))

        bottom = ttk.Frame(self, padding=(10, 5))
        bottom.pack(fill=tk.X)

        self.start_btn = ttk.Button(bottom, text="Start", command=self._on_start)
        self.start_btn.pack(side=tk.LEFT, padx=4)
        self.stop_btn = ttk.Button(bottom, text="Stop", command=self._on_stop)
        self.stop_btn.pack(side=tk.LEFT, padx=4)
        self.engine_status_var = tk.StringVar(value="engine: stopped")
        ttk.Label(bottom, textvariable=self.engine_status_var).pack(side=tk.LEFT, padx=20)

        self.user_module_var = tk.StringVar(value="")
        self.load_button = ttk.Button(
            bottom, text="Load module…", command=self._on_load_user_module
        )
        self.load_button.pack(side=tk.LEFT, padx=4)
        self.edit_button = ttk.Button(bottom, text="Edit…", command=self._on_edit_module)
        self.edit_button.pack(side=tk.LEFT, padx=(0, 4))
        self.module_status_var = tk.StringVar(value="module: —")
        ttk.Label(bottom, textvariable=self.module_status_var, foreground="#7f8c8d").pack(
            side=tk.LEFT, padx=(12, 0)
        )
        ttk.Button(bottom, text="Connect", command=self._on_connect).pack(side=tk.RIGHT, padx=4)
        ttk.Button(bottom, text="Simulator", command=self._on_simulator).pack(
            side=tk.RIGHT, padx=4
        )

        # watches body
        watches_body = self.watches_section.body
        self.watch_list = tk.Listbox(
            watches_body,
            height=5,
            bg=DARK["field"],
            fg=DARK["fg"],
            selectbackground=DARK["button_active"],
            highlightthickness=0,
        )
        self.watch_list.pack(fill=tk.X)

        watch_input_frame = ttk.Frame(watches_body)
        watch_input_frame.pack(fill=tk.X, pady=(4, 0))
        self.watch_entry = ttk.Entry(watch_input_frame, width=40)
        self.watch_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(watch_input_frame, text="Add watch", command=self._on_add_watch).pack(
            side=tk.LEFT, padx=(4, 0)
        )

    # ---------------------------------------------------------------- devices
    def _on_simulator(self) -> None:
        """Окно виртуальных устройств; открытие сразу включает симуляцию."""
        from .simulator_window import SimulatorWindow

        window = getattr(self, "simulator_window", None)
        if window is not None and window.winfo_exists():
            window.lift()
            window.focus_set()
            return
        # SimulatorWindow enables the simulator in its constructor, so the
        # window never opens in the disabled state.
        self.simulator_window = SimulatorWindow(self, self.engine)

    def _on_connect(self) -> None:
        if getattr(self, "connect_window", None) and self.connect_window.winfo_exists():
            self.connect_window.lift()
            return
        window = self.connect_window = tk.Toplevel(self)
        window.title("Device connection")
        window.geometry("700x420")
        window.transient(self)
        body = ttk.Frame(window, padding=20)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Bluetooth · Connection", font=("Segoe UI", 16, "bold")).pack(anchor="w")
        ttk.Label(body, text="Saved devices connect automatically.", wraplength=640).pack(anchor="w", pady=10)
        status = tk.StringVar()
        ttk.Label(body, textvariable=status).pack(anchor="w", pady=6)
        log = tk.Text(body, height=10, wrap="word", font=("Consolas", 10))
        log.pack(fill="both", expand=True, pady=10)
        button = ttk.Button(body, text="Find and connect", command=self.engine.start_connect)
        button.pack(side="left")
        ttk.Button(body, text="Close", command=window.destroy).pack(side="right")
        def refresh():
            if not window.winfo_exists():
                return
            busy = self.engine._reconnect_running
            status.set("Searching and connecting…" if busy else f"Devices connected: {len(self.engine.connected_devices)}")
            button.configure(state="disabled" if busy else "normal")
            log.configure(state="normal")
            log.delete("1.0", "end")
            log.insert("end", "\n".join(self.engine.logs[-60:]))
            log.configure(state="disabled")
            log.see("end")
            window.after(500, refresh)
        refresh()

    def _rebuild_pawprint_panels(self) -> None:
        # Remove panels for pawprints that are no longer present
        for key in list(self.pawprint_panels.keys()):
            if key not in self.engine.pawprints:
                self.pawprint_panels[key].destroy()
                del self.pawprint_panels[key]

        # Add panels for new pawprints
        for key in sorted(self.engine.pawprints.keys()):
            if key not in self.pawprint_panels:
                panel = PawPrintPanel(self.pawprint_container, self.engine, key)
                panel.pack(fill="x", padx=2, pady=1)
                self.pawprint_panels[key] = panel

    # ---------------------------------------------------------------- watches
    def _make_getter(self, name: str):
        if name.startswith("coyote."):
            attr = name.split(".", 1)[1]

            def getter() -> object:
                return getattr(self.engine.coyote, attr) if self.engine.coyote else None

            return getter

        if name.startswith("pawprint."):
            parts = name.split(".")
            key = parts[1]
            path = parts[2:]

            device = self.engine.get_pawprint(key)

            def pawgetter() -> object:
                obj: object = device
                for part in path:
                    if obj is None:
                        return None
                    obj = getattr(obj, part, None)
                return obj

            return pawgetter

        def fallback() -> object:
            return None

        return fallback

    def _on_add_watch(self) -> None:
        name = self.watch_entry.get().strip()
        if not name or name in self.watch_names:
            return
        self.engine.watch(name, self._make_getter(name))
        self.watch_names.append(name)
        self._refresh_watches()

    def _refresh_watches(self) -> None:
        self.watch_list.delete(0, tk.END)
        for name in self.watch_names:
            self.watch_list.insert(tk.END, f"{name} = {self.engine.get_watch_value(name)}")

    # -------------------------------------------------------------- lifecycle
    def _on_start(self) -> None:
        self.engine.start()
        self.engine_status_var.set("engine: started")
        self._refresh_watches()

    def _on_stop(self) -> None:
        self.engine.stop()
        self.engine_status_var.set("engine: stopped")
        self._refresh_watches()

    def _on_load_user_module(self) -> None:
        """Кнопка «Load module…»: выбираем файл модуля в диалоге."""
        current = self.user_module_var.get().strip()
        if current:
            initial_dir = Path(current).parent
        else:
            initial_dir = project_root() / "user_logic"

        options = {
            "parent": self,
            "title": "Select session module",
            "filetypes": (("Python module", "*.py"), ("All files", "*.*")),
        }
        if initial_dir.is_dir():
            options["initialdir"] = str(initial_dir)

        path = filedialog.askopenfilename(**options)
        if not path:
            return
        self._load_module_path(path)

    def _load_module_path(self, path: str) -> None:
        """Подхватить модуль по пути (общая точка для диалога и тестов)."""
        self.user_module_var.set(path)
        self.engine.set_user_module(path)
        self._refresh_module_status()

    def _on_edit_module(self) -> None:
        """Открыть редактор для текущего модуля (или выбрать файл)."""
        from .editor_window import CodeEditor

        path = self.engine.user_module_path
        if not path:
            chosen = filedialog.askopenfilename(
                parent=self,
                title="Open module in editor",
                initialdir=str(project_root() / "user_logic"),
                filetypes=(("Python module", "*.py"), ("All files", "*.*")),
            )
            if not chosen:
                return
            path = chosen

        editor = getattr(self, "_editor", None)
        if editor is not None and editor.winfo_exists():
            editor.path = Path(path)
            editor.load_file()
            editor.lift()
            editor.focus_set()
            return

        self._editor = CodeEditor(self, self.engine, path)
        self._editor.focus_set()

    def _refresh_module_status(self) -> None:
        name = self.engine.module_name
        self.module_status_var.set(f"module: {name}" if name else "module: —")

    # ---------------------------------------------------------------- listeners
    def _start_polling(self) -> None:
        self._poll_ui()

    def _start_event_pump(self) -> None:
        """Насос событий: раз в 10 мс отдаём модулю накопленное из очереди."""
        self._pump_events()

    def _pump_events(self) -> None:
        self.engine.pump_module_events()
        self.after(10, self._pump_events)

    def _poll_ui(self) -> None:
        self.engine.tick_module()
        # Дорожки выхода живут своим темпом: поток B0 не шлёт notify_state.
        self.coyote_panel.refresh_scopes()
        self._refresh_log()
        if self.engine.drain_state():
            self._refresh_all()
        else:
            self._refresh_live_frames()
        # Переподключение к сохранённым устройствам в цикле (если нет коннекта)
        self._reconnect_tick = getattr(self, "_reconnect_tick", 0) + 1
        if self._reconnect_tick >= 40:  # ~2 секунды
            self._reconnect_tick = 0
            self.engine.reconnect_if_needed()
        self.after(50, self._poll_ui)

    def _refresh_log(self) -> None:
        """Показывает в панели всё, что напечатали движок, устройства и модули."""
        from engine import logbus

        version = logbus.version()
        if version == self._log_version:
            return
        self._log_version = version
        self.log_view.set_lines(logbus.snapshot()[-400:])

    def _refresh_live_frames(self) -> None:
        """Перерисовывает панели PawPrint, у которых пришёл новый D0-кадр."""
        for key, panel in self.pawprint_panels.items():
            device = self.engine.get_pawprint(key)
            if device is not None and device.frame_count != panel._last_frame_count:
                panel.refresh()

    def _refresh_all(self) -> None:
        self.coyote_panel.refresh()
        self._rebuild_pawprint_panels()
        for panel in self.pawprint_panels.values():
            panel.refresh()
        self._refresh_watches()
        self._refresh_module_status()


if __name__ == "__main__":
    main()
