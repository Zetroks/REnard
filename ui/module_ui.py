"""Окно модуля: тачпад, кнопки, LCD, пилюли, слайдер, бар, выбор PawPrint.

Модуль создаёт окно через `app.window(...)` в `init` (Tk-поток). Виджеты можно
складывать в группы, раскладка — сетка (по умолчанию), колонка, строка или ручная.
"""

from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk
from typing import Callable, Iterable, Optional

from engine import sandbox

from .main_window import DARK, PAWPRINT_COLORS
from .widgets import LcdSpinbox, bind_wheel


class Touchpad(tk.Canvas):
    """Площадка, отдающая позицию мыши в долях 0..1."""

    def __init__(
        self,
        parent,
        caption: str = "",
        on_enter: Optional[Callable[[], None]] = None,
        on_leave: Optional[Callable[[], None]] = None,
        on_touch: Optional[Callable[[float, float], None]] = None,
        on_release: Optional[Callable[[float, float], None]] = None,
        width: int = 100,
        height: int = 80,
    ) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=DARK["panel"],
            highlightthickness=1,
            highlightbackground=DARK["border"],
            bd=0,
            cursor="crosshair",
        )
        self.caption = caption
        self.on_enter = sandbox.guard(on_enter)
        self.on_leave = sandbox.guard(on_leave)
        self.on_touch = sandbox.guard(on_touch)
        self.on_release = sandbox.guard(on_release)
        self.last_point: tuple[float, float] = (0.0, 0.0)
        self._hover = False

        self.bind("<Configure>", lambda _event: self._redraw())
        self.bind("<Enter>", self._handle_enter)
        self.bind("<Leave>", self._handle_leave)
        self.bind("<ButtonPress-1>", self._handle_press)
        self.bind("<B1-Motion>", self._handle_drag)
        self.bind("<ButtonRelease-1>", self._handle_release)

    # ------------------------------------------------------------- геометрия
    def _size(self) -> tuple[int, int]:
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 1:
            width = int(float(self.cget("width")) or 100)
        if height <= 1:
            height = int(float(self.cget("height")) or 80)
        return width, height

    def relative(self, x: float, y: float) -> tuple[float, float]:
        width, height = self._size()
        return (
            min(1.0, max(0.0, x / max(1, width))),
            min(1.0, max(0.0, y / max(1, height))),
        )

    def get_rel_mouse_pos(self) -> tuple[float, float]:
        return self.last_point

    # --------------------------------------------------------------- события
    def _handle_enter(self, _event=None):
        self._hover = True
        self._redraw()
        if self.on_enter is not None:
            self.on_enter()

    def _handle_leave(self, _event=None):
        self._hover = False
        self._redraw()
        if self.on_leave is not None:
            self.on_leave()

    def _handle_press(self, event):
        self.last_point = self.relative(event.x, event.y)
        self._redraw()
        if self.on_touch is not None:
            self.on_touch(*self.last_point)

    def _handle_drag(self, event):
        self.last_point = self.relative(event.x, event.y)
        self._redraw()
        if self.on_touch is not None:
            self.on_touch(*self.last_point)

    def _handle_release(self, event):
        self.last_point = self.relative(event.x, event.y)
        self._redraw()
        if self.on_release is not None:
            self.on_release(*self.last_point)

    # ------------------------------------------------------------- отрисовка
    def _redraw(self) -> None:
        self.delete("all")
        width, height = self._size()
        border = DARK["button_active"] if self._hover else DARK["border"]
        self.configure(highlightbackground=border)
        if self.caption:
            self.create_text(
                width / 2, 12, text=self.caption, fill=DARK["muted"], font=("Segoe UI", 9)
            )
        x = self.last_point[0] * width
        y = self.last_point[1] * height
        if self.last_point != (0.0, 0.0):
            self.create_line(x - 6, y, x + 6, y, fill=DARK["muted"])
            self.create_line(x, y - 6, x, y + 6, fill=DARK["muted"])
            self.create_oval(x - 4, y - 4, x + 4, y + 4, outline=DARK["fg"], width=1)


class ModuleButton(ttk.Frame):
    """Кнопка с текстом и тремя событиями."""

    def __init__(
        self,
        parent,
        text: str,
        on_click: Optional[Callable[[], None]] = None,
        on_press: Optional[Callable[[], None]] = None,
        on_release: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(parent)
        on_click = sandbox.guard(on_click)
        on_press = sandbox.guard(on_press)
        on_release = sandbox.guard(on_release)
        self.button = ttk.Button(self, text=text, command=on_click)
        self.button.pack(fill="both", expand=True)
        if on_press is not None:
            self.button.bind("<ButtonPress-1>", lambda _event: on_press())
        if on_release is not None:
            self.button.bind("<ButtonRelease-1>", lambda _event: on_release())


class ModuleField(ttk.Frame):
    """LCD-счётчик с подписью."""

    def __init__(
        self,
        parent,
        caption: str = "",
        value: int = 0,
        minimum: int = 0,
        maximum: int = 100,
        step: int = 1,
        on_change: Optional[Callable[[int], None]] = None,
    ) -> None:
        super().__init__(parent)
        if caption:
            ttk.Label(self, text=caption).pack(anchor="w")
        self.spin = LcdSpinbox(
            self,
            value=value,
            minimum=minimum,
            maximum=maximum,
            step=step,
            command=sandbox.guard(on_change),
            font=("Consolas", 15, "bold"),
        )
        self.spin.pack(anchor="w")

    def get(self) -> int:
        return self.spin.get()

    def set(self, value: int, notify: bool = False) -> None:
        self.spin.set(value, notify=notify)


class ModuleSlider(ttk.Frame):
    """Плавная регулировка с подписью и числом. Поддерживает дробный шаг."""

    def __init__(
        self,
        parent,
        caption: str = "",
        value: float = 0,
        minimum: float = 0,
        maximum: float = 100,
        step: float = 1,
        decimals: int = 0,
        on_change: Optional[Callable[[float], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.minimum = minimum
        self.maximum = maximum
        self.step = step or 1
        self.decimals = decimals
        self.on_change = sandbox.guard(on_change)

        header = ttk.Frame(self)
        header.pack(fill="x")
        if caption:
            ttk.Label(header, text=caption).pack(side="left")
        self.value_label = ttk.Label(header, text=self._format(value))
        self.value_label.pack(side="right")

        self.var = tk.DoubleVar(master=self, value=float(value))
        self.scale = ttk.Scale(
            self,
            from_=minimum,
            to=maximum,
            orient="horizontal",
            variable=self.var,
            command=self._on_scale,
        )
        self.scale.pack(fill="x")
        bind_wheel(self.scale, self._wheel, step=self.step)
        bind_wheel(self, self._wheel, step=self.step)

    def _wheel(self, delta: float) -> None:
        """Одно деление колеса = один шаг слайдера."""
        self.set(self.get() + delta, notify=True)

    def _format(self, value: float) -> str:
        return f"{value:.{self.decimals}f}"

    def _round(self, value: float) -> float:
        return round(round(float(value) / self.step) * self.step, self.decimals)

    def _on_scale(self, value) -> None:
        rounded = self._round(value)
        self.value_label.configure(text=self._format(rounded))
        if self.on_change is not None:
            self.on_change(rounded)

    def get(self) -> float:
        return round(float(self.var.get()), self.decimals)

    def set(self, value: float, notify: bool = False) -> None:
        value = max(self.minimum, min(self.maximum, value))
        self.var.set(value)
        self.value_label.configure(text=self._format(value))
        if notify and self.on_change is not None:
            self.on_change(value)


class ModuleBar(ttk.Frame):
    """Полоса-индикатор (0…maximum) на canvas — полностью в тёмной палитре."""

    def __init__(
        self,
        parent,
        caption: str = "",
        value: float = 0,
        maximum: float = 100,
    ) -> None:
        super().__init__(parent)
        self.maximum = maximum if maximum else 1
        self._value = float(value)
        if caption:
            ttk.Label(self, text=caption).pack(anchor="w")
        self.canvas = tk.Canvas(
            self,
            height=16,
            bg=DARK["field"],
            highlightthickness=1,
            highlightbackground=DARK["border"],
            bd=0,
        )
        self.canvas.pack(fill="x")
        self.canvas.bind("<Configure>", lambda _event: self._redraw())
        self._redraw()

    def _redraw(self) -> None:
        self.canvas.delete("all")
        width = self.canvas.winfo_width() or 200
        height = self.canvas.winfo_height() or 16
        ratio = max(0.0, min(1.0, self._value / self.maximum))
        filled = width * ratio
        if filled > 0:
            self.canvas.create_rectangle(0, 0, filled, height, fill="#57ff57", outline="")

    def set(self, value: float) -> None:
        self._value = max(0.0, min(self.maximum, float(value)))
        self._redraw()

    def get(self) -> float:
        return self._value


class PawSelector(ttk.Frame):
    """Выбор одного PawPrint по цвету его индикатора."""

    def __init__(
        self,
        parent,
        engine=None,
        caption: str = "",
        on_change: Optional[Callable[[str], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.on_change = sandbox.guard(on_change)
        self._selected: Optional[str] = None
        self._keys: list[str] = []
        self._chips: dict[str, tk.Canvas] = {}
        self._alive = True

        if caption:
            ttk.Label(self, text=caption).pack(anchor="w")
        self.row = ttk.Frame(self)
        self.row.pack(fill="x")
        self._rebuild()
        self._auto_refresh()

    # ------------------------------------------------------------------ логика
    def _pawprints(self) -> dict[str, object]:
        if self.engine is None:
            return {}
        keys = getattr(self.engine, "pawprints", {})
        result = {}
        for key in sorted(keys):
            device = self.engine.get_pawprint(key)
            if device is not None and getattr(device, "connected", False):
                result[key] = device
        return result

    def _rebuild(self) -> None:
        devices = self._pawprints()
        if sorted(devices) == self._keys:
            return
        self._keys = sorted(devices)
        for chip in self._chips.values():
            chip.destroy()
        self._chips.clear()
        if not self._keys:
            ttk.Label(self.row, text="none connected", foreground=DARK["muted"]).pack(side="left")
            return
        for key in self._keys:
            color = int(getattr(devices[key], "led_color", 1) or 1)
            chip = tk.Canvas(
                self.row,
                width=22,
                height=22,
                bg=DARK["panel"],
                highlightthickness=2,
                highlightbackground=DARK["border"],
                bd=0,
                cursor="hand2",
            )
            chip.create_rectangle(
                2, 2, 20, 20, outline="", fill=PAWPRINT_COLORS.get(color, "#888888")
            )
            chip.bind("<Button-1>", lambda _event, k=key: self.set(k, notify=True))
            chip.pack(side="left", padx=(0, 6))
            self._chips[key] = chip
        if self._selected not in self._keys:
            self._selected = self._keys[0]
        self._refresh_selection()

    def _refresh_selection(self) -> None:
        for key, chip in self._chips.items():
            active = key == self._selected
            chip.configure(
                highlightbackground=DARK["fg"] if active else DARK["border"],
                highlightthickness=2 if active else 1,
            )

    def _auto_refresh(self) -> None:
        if not self._alive:
            return
        try:
            self._rebuild()
            self.after(500, self._auto_refresh)
        except tk.TclError:
            self._alive = False

    def get(self) -> Optional[str]:
        return self._selected

    def set(self, key: Optional[str], notify: bool = False) -> None:
        if key is not None and key not in self._keys:
            return
        changed = key != self._selected
        self._selected = key
        self._refresh_selection()
        if changed and notify and self.on_change is not None:
            self.on_change(key)

    def destroy(self) -> None:
        self._alive = False
        super().destroy()


class PawCalibrator(ttk.Frame):
    """Toggle-to-calibrate PawPrint position boxes with a live signed distance.

    The widget has exactly two calibration buttons at the top: "Calibrate pos 1"
    and "Calibrate pos 2". Clicking one starts recording min/max angles for that
    position; the label changes to "Stop pos N" and clicking it again stops the
    recording and stores the box. Starting one position stops the other, so the
    two positions are mutually exclusive.

    Every connected PawPrint gets a row with only its indicator colour and an
    "include" checkbox. While recording, the widget samples ``angle_x``,
    ``angle_y`` and ``angle_z`` from the ``raw_frame`` of every included device
    (frames arrive ~10 Hz, the widget polls at 20 Hz) and keeps the min/max per
    axis. Only devices that produced frames during that recording get a stored
    box; excluded devices are ignored. Moving every included PawPrint to the
    position during one recording therefore calibrates them together.

    Distance for one device and one position (per-axis overshoot over x/y/z)::

        outside = sum(max(0, min_axis - angle, angle - max_axis))
        margin  = min(angle - min_axis, max_axis - angle)
        value   = -margin  if outside == 0   (inside the box: deeper is lower)
                  outside  if outside > 0    (outside the box: positive)

    Aggregation over included devices calibrated for that position: if any
    device value is positive, the total is the sum of only the positive
    values; otherwise it is the sum of the negative values. With no calibrated
    device (or no current frame) the distance is ``None`` and the label shows
    an en dash.
    """

    REFRESH_MS = 500
    UPDATE_MS = 50
    AXES = ("x", "y", "z")
    POSITIONS = ("pos1", "pos2")

    def __init__(
        self,
        parent,
        engine=None,
        on_change: Optional[Callable[[], None]] = None,
        caption: str = "",
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.on_change = sandbox.guard(on_change)
        self._alive = True
        self._keys: list[str] = []
        self._rows: dict[str, ttk.Frame] = {}
        self._vars: dict[str, tk.BooleanVar] = {}
        self._ranges: dict[str, dict[str, dict[str, float]]] = {}
        self._recording: Optional[str] = None
        self._rec_min: dict[str, dict[str, float]] = {}
        self._rec_max: dict[str, dict[str, float]] = {}
        self._rec_samples: dict[str, int] = {}
        self._empty_label: Optional[ttk.Label] = None

        if caption:
            ttk.Label(self, text=caption).pack(anchor="w")
        self.toolbar = ttk.Frame(self)
        self.toolbar.pack(fill="x", pady=(0, 4))
        self.pos_buttons: dict[str, ttk.Button] = {}
        for position in self.POSITIONS:
            button = ttk.Button(
                self.toolbar,
                text=self._calibrate_text(position),
                takefocus=False,
                command=lambda p=position: self._start_calibration(p),
            )
            button.pack(side="left", padx=(0, 4))
            self.pos_buttons[position] = button
        self.rows = ttk.Frame(self)
        self.rows.pack(fill="x")
        self.pos1_label = ttk.Label(self, text=self._distance_text("pos1", None))
        self.pos1_label.pack(anchor="w", pady=(6, 0))
        self.pos2_label = ttk.Label(self, text=self._distance_text("pos2", None))
        self.pos2_label.pack(anchor="w")

        self._rebuild()
        self._update_labels()
        self._auto_refresh()
        self._auto_update()

    # ------------------------------------------------------------------ devices
    def _pawprints(self) -> dict[str, object]:
        if self.engine is None:
            return {}
        result = {}
        for key in sorted(getattr(self.engine, "pawprints", {})):
            device = self.engine.get_pawprint(key)
            if device is not None and getattr(device, "connected", False):
                result[key] = device
        return result

    def _included_value(self, key: str) -> bool:
        variable = self._vars.get(key)
        return bool(variable is not None and variable.get())

    def included_keys(self) -> list[str]:
        """Connected PawPrint keys whose "include" checkbox is ticked."""
        return [key for key in self._keys if self._included_value(key)]

    def set_included(self, key: str, included: bool = True) -> None:
        """Check or uncheck a device programmatically (same as clicking the box)."""
        variable = self._vars.get(key)
        if variable is None:
            return
        variable.set(bool(included))
        self._on_inclusion_changed()

    # ------------------------------------------------------------------ layout
    def refresh(self) -> None:
        """Re-scan connected PawPrints and redraw rows (also samples a recording)."""
        self._rebuild(force=True)
        if self._recording is not None:
            self._record_sample()
        self._update_labels()

    def _rebuild(self, force: bool = False) -> None:
        devices = self._pawprints()
        keys = sorted(devices)
        if not force and keys == self._keys:
            return
        for row in self._rows.values():
            row.destroy()
        self._rows.clear()
        for key in list(self._vars):
            if key not in devices:
                self._vars.pop(key, None)
        if self._empty_label is not None:
            self._empty_label.destroy()
            self._empty_label = None
        self._keys = keys
        for key in keys:
            if key not in self._vars:
                self._vars[key] = tk.BooleanVar(master=self, value=True)
            self._make_row(key, devices[key])
        if not keys:
            self._empty_label = ttk.Label(
                self.rows, text="none connected", foreground=DARK["muted"]
            )
            self._empty_label.pack(anchor="w")
        self._update_labels()

    def _make_row(self, key: str, device) -> None:
        row = ttk.Frame(self.rows)
        row.pack(fill="x", pady=1)

        color = int(getattr(device, "led_color", 1) or 1)
        swatch = tk.Canvas(
            row,
            width=18,
            height=18,
            bg=DARK["panel"],
            highlightthickness=1,
            highlightbackground=DARK["border"],
            bd=0,
        )
        swatch.create_rectangle(
            1, 1, 17, 17, outline="", fill=PAWPRINT_COLORS.get(color, "#888888")
        )
        swatch.pack(side="left", padx=(0, 4))

        include = ttk.Checkbutton(
            row,
            text="include",
            variable=self._vars[key],
            command=self._on_inclusion_changed,
        )
        include.pack(side="left")

        self._rows[key] = row

    # ------------------------------------------------------------- калибровка
    def _angles_for(self, key: str) -> Optional[dict[str, float]]:
        if self.engine is None:
            return None
        device = self.engine.get_pawprint(key)
        if device is None or not getattr(device, "connected", False):
            return None
        return self._angles(device)

    @classmethod
    def _angles(cls, device) -> Optional[dict[str, float]]:
        """Angles from ``device.raw_frame``; a plain angle_* device also works."""
        frame = getattr(device, "raw_frame", None)
        source = frame if frame is not None else device
        values = {}
        for axis in cls.AXES:
            raw = getattr(source, f"angle_{axis}", None)
            if raw is None:
                return None
            try:
                values[axis] = float(raw)
            except (TypeError, ValueError):
                return None
        return values

    def _calibrate_text(self, position: str) -> str:
        """Label for a position button: "Stop pos N" while it is recording."""
        state = "Stop" if self._recording == position else "Calibrate"
        return f"{state} pos {position[-1]}"

    def _refresh_buttons(self) -> None:
        for position, button in self.pos_buttons.items():
            button.configure(text=self._calibrate_text(position))

    def _start_calibration(self, position: str) -> None:
        """Toggle recording for a position (the top button command).

        Clicking the button of the position that is already recording stops it.
        Clicking the other position first stops and stores the current
        recording, then starts the new one (positions are mutually exclusive).
        """
        if position not in self.POSITIONS:
            return
        if self._recording == position:
            self._stop_calibration()
            return
        if self._recording is not None:
            self._stop_calibration()
        self._recording = position
        self._rec_min = {}
        self._rec_max = {}
        self._rec_samples = {}
        self._record_sample()
        self._refresh_buttons()
        self._update_labels()

    def _stop_calibration(self) -> None:
        """Stop recording, store the boxes and notify the module."""
        position = self._recording
        if position is None:
            return
        self._record_sample()
        self._recording = None
        self._refresh_buttons()
        included = set(self.included_keys())
        changed = False
        for key, mins in self._rec_min.items():
            if key not in included:
                continue
            maxs = self._rec_max.get(key)
            if maxs is None:
                continue
            box = self._ranges.setdefault(key, {})
            box[position] = {
                "x_min": mins["x"],
                "x_max": maxs["x"],
                "y_min": mins["y"],
                "y_max": maxs["y"],
                "z_min": mins["z"],
                "z_max": maxs["z"],
                "samples": self._rec_samples.get(key, 0),
            }
            changed = True
        self._rec_min = {}
        self._rec_max = {}
        self._rec_samples = {}
        self._update_labels()
        if changed:
            self._notify()

    def _record_sample(self) -> None:
        if self._recording is None:
            return
        for key in self.included_keys():
            angles = self._angles_for(key)
            if angles is None:
                continue
            mins = self._rec_min.get(key)
            if mins is None:
                self._rec_min[key] = dict(angles)
                self._rec_max[key] = dict(angles)
            else:
                maxs = self._rec_max[key]
                for axis in self.AXES:
                    value = angles[axis]
                    if value < mins[axis]:
                        mins[axis] = value
                    if value > maxs[axis]:
                        maxs[axis] = value
            self._rec_samples[key] = self._rec_samples.get(key, 0) + 1

    def ranges(self) -> dict[str, dict[str, dict[str, float]]]:
        """Copy of recorded boxes: key -> {"pos1": {...}, "pos2": {...}}."""
        return {
            key: {position: dict(values) for position, values in positions.items()}
            for key, positions in self._ranges.items()
        }

    # --------------------------------------------------------------- дистанция
    @classmethod
    def _device_distance(cls, angles: dict[str, float], box: dict[str, float]) -> float:
        outside = 0.0
        margin: Optional[float] = None
        for axis in cls.AXES:
            angle = angles[axis]
            low = float(box[f"{axis}_min"])
            high = float(box[f"{axis}_max"])
            outside += max(0.0, low - angle, angle - high)
            axis_margin = min(angle - low, high - angle)
            margin = axis_margin if margin is None else min(margin, axis_margin)
        if outside > 0:
            return outside
        return -(margin or 0.0)

    def distance(self, position: str) -> Optional[float]:
        """Aggregated distance for "pos1"/"pos2", or None when not calibrated."""
        if position not in self.POSITIONS:
            return None
        values = []
        for key in self.included_keys():
            angles = self._angles_for(key)
            box = self._ranges.get(key, {}).get(position)
            if angles is None or box is None:
                continue
            values.append(self._device_distance(angles, box))
        if not values:
            return None
        positives = [value for value in values if value > 0]
        if positives:
            return sum(positives)
        return sum(values)

    def distances(self) -> dict[str, Optional[float]]:
        return {position: self.distance(position) for position in self.POSITIONS}

    @staticmethod
    def _distance_text(position: str, value: Optional[float]) -> str:
        number = "–" if value is None else f"{value:.1f}"
        return f"pos {position[-1]} distance: {number}"

    def _update_labels(self) -> None:
        values = self.distances()
        self.pos1_label.configure(text=self._distance_text("pos1", values["pos1"]))
        self.pos2_label.configure(text=self._distance_text("pos2", values["pos2"]))

    def _on_inclusion_changed(self) -> None:
        self._update_labels()
        self._notify()

    def _notify(self) -> None:
        if self.on_change is not None:
            self.on_change()

    # ------------------------------------------------------------------- таймеры
    def _auto_refresh(self) -> None:
        if not self._alive:
            return
        try:
            self._rebuild()
            self.after(self.REFRESH_MS, self._auto_refresh)
        except tk.TclError:
            self._alive = False

    def _auto_update(self) -> None:
        if not self._alive:
            return
        try:
            self._tick()
            self.after(self.UPDATE_MS, self._auto_update)
        except tk.TclError:
            self._alive = False

    def _tick(self) -> None:
        if not self._alive:
            return
        if self._recording is not None:
            self._record_sample()
        self._update_labels()

    def destroy(self) -> None:
        self._alive = False
        super().destroy()


class ModuleFactories:
    """Фабрики виджетов, общие для окна и групп."""

    engine = None
    body: tk.Widget
    _widgets: list

    def touchpad(self, caption: str = "", **callbacks) -> Touchpad:
        return self._add(Touchpad(self.body, caption=caption, **callbacks))

    def button(self, text: str, **callbacks) -> ModuleButton:
        return self._add(ModuleButton(self.body, text, **callbacks))

    def field(self, caption: str = "", **kwargs) -> ModuleField:
        return self._add(ModuleField(self.body, caption=caption, **kwargs))

    lcd = field

    def slider(self, caption: str = "", **kwargs) -> ModuleSlider:
        return self._add(ModuleSlider(self.body, caption=caption, **kwargs))

    def bar(self, caption: str = "", **kwargs) -> ModuleBar:
        return self._add(ModuleBar(self.body, caption=caption, **kwargs))

    def pill(self, caption: str = "", **kwargs) -> "Pill":
        return self._add(Pill(self.body, caption=caption, **kwargs))

    def paw_selector(self, caption: str = "", **kwargs) -> PawSelector:
        return self._add(PawSelector(self.body, engine=self.engine, caption=caption, **kwargs))

    def paw_calibrator(self, caption: str = "", **kwargs) -> PawCalibrator:
        return self._add(
            PawCalibrator(self.body, engine=self.engine, caption=caption, **kwargs)
        )

    def label(self, text: str) -> ttk.Label:
        return self._add(ttk.Label(self.body, text=text))

    def canvas(self, height: int = 70) -> tk.Canvas:
        """Пустой тёмный холст для своей графики (без импорта tkinter в модуле)."""
        widget = tk.Canvas(
            self.body,
            height=height,
            bg=DARK["panel"],
            highlightthickness=1,
            highlightbackground=DARK["border"],
            bd=0,
        )
        return self._add(widget)


class Pill(ttk.Frame):
    """Переключатель из нескольких вариантов."""

    def __init__(
        self,
        parent,
        caption: str = "",
        options: Iterable[str] = (),
        value: Optional[str] = None,
        on_change: Optional[Callable[[str], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.options = list(options)
        self.on_change = sandbox.guard(on_change)
        self._value = value if value in self.options else (self.options[0] if self.options else "")

        if caption:
            ttk.Label(self, text=caption).pack(anchor="w")
        self.row = ttk.Frame(self)
        self.row.pack(fill="x")
        self._buttons: dict[str, ttk.Button] = {}
        for option in self.options:
            button = ttk.Button(
                self.row,
                text=option,
                takefocus=False,
                style="Pill.TButton",
                command=lambda o=option: self.set(o, notify=True),
            )
            self._buttons[option] = button
        self._layout_buttons()
        self._refresh()

    def _layout_buttons(self) -> None:
        """До трёх вариантов — в строку, больше — в две колонки."""
        count = len(self.options)
        columns = 2 if count > 3 else max(1, count)
        for column in range(4):
            self.row.columnconfigure(column, weight=0, uniform="")
        for index, option in enumerate(self.options):
            row, column = divmod(index, columns)
            self._buttons[option].grid(row=row, column=column, sticky="ew", padx=(0, 4), pady=1)
        for column in range(columns):
            self.row.columnconfigure(column, weight=1, uniform="pill")

    def get(self) -> str:
        return self._value

    def set(self, value: str, notify: bool = False) -> None:
        if value not in self.options:
            return
        changed = value != self._value
        self._value = value
        self._refresh()
        if changed and notify and self.on_change is not None:
            self.on_change(value)

    def _refresh(self) -> None:
        for option, button in self._buttons.items():
            marker = "●" if option == self._value else "○"
            button.configure(text=f"{marker} {option}")


class ModuleGroup(tk.Frame, ModuleFactories):
    """Группа виджетов с подписью: одна ячейка в раскладке окна."""

    def __init__(
        self,
        parent,
        caption: str = "",
        engine=None,
        layout: str = "column",
    ) -> None:
        super().__init__(
            parent,
            bg=DARK["bg"],
            highlightbackground=DARK["border"],
            highlightthickness=1,
            bd=0,
            padx=4,
            pady=4,
        )
        self.engine = engine
        if caption:
            ttk.Label(self, text=caption, foreground=DARK["muted"]).pack(anchor="w")
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        self._widgets: list = []
        self._layout = layout
        self._free_mode = False

    def layout(self, mode: str = "column") -> None:
        self._layout = mode
        self._free_mode = mode == "free"
        self._apply_layout()

    def free(self, widget, x: float, y: float, w: float, h: float) -> None:
        self._free_mode = True
        widget.place(relx=x, rely=y, relwidth=w, relheight=h)

    def _add(self, widget):
        self._widgets.append(widget)
        if not self._free_mode:
            self._apply_layout()
        return widget

    def _apply_layout(self) -> None:
        if self._free_mode:
            return
        for widget in self._widgets:
            widget.pack_forget()
        if self._layout == "row":
            for widget in self._widgets:
                widget.pack(side="left", fill="both", expand=True, padx=2, pady=2)
        else:
            for widget in self._widgets:
                widget.pack(fill="x", padx=2, pady=2)


class ModuleWindow(tk.Toplevel, ModuleFactories):
    """Окно модуля: набор виджетов и раскладка."""

    def __init__(self, engine, title: str = "Module", size: tuple[int, int] = (360, 360)) -> None:
        super().__init__()
        self.engine = engine
        self.title(title)
        self.geometry(f"{size[0]}x{size[1]}")
        self.minsize(220, 160)
        self.configure(bg=DARK["bg"])
        self.body = ttk.Frame(self, padding=10)
        self.body.pack(fill="both", expand=True)

        style = ttk.Style(self)
        style.configure("Pill.TButton", padding=(6, 3), font=("Segoe UI", 9))
        style.configure(
            "Horizontal.TProgressbar",
            background=DARK["fg"],
            troughcolor=DARK["field"],
            bordercolor=DARK["border"],
            lightcolor=DARK["fg"],
            darkcolor=DARK["fg"],
        )
        style.configure(
            "TScale",
            background=DARK["button_active"],
            troughcolor=DARK["field"],
            bordercolor=DARK["border"],
            sliderlength=18,
        )
        style.configure("TGroup.TFrame", background=DARK["bg"], bordercolor=DARK["border"])

        self._widgets: list[tk.Widget] = []
        self._layout = "grid"
        self._free_mode = False
        self._closed = False
        self._close_callbacks: list[Callable[[], None]] = []
        self.protocol("WM_DELETE_WINDOW", self.close)

    # --------------------------------------------------------------- группы
    def group(self, caption: str = "", layout: str = "column") -> ModuleGroup:
        widget = ModuleGroup(self.body, caption=caption, engine=self.engine, layout=layout)
        self._add(widget)
        return widget

    # ----------------------------------------------------------- ручная сетка
    def layout(self, mode: str = "grid") -> None:
        """`grid` (по умолчанию), `column`, `row` или `free`."""
        self._layout = mode if mode in ("grid", "column", "row", "free") else "grid"
        self._free_mode = self._layout == "free"
        self._apply_layout()

    def free(self, widget, x: float, y: float, w: float, h: float) -> None:
        """Ручное размещение в долях окна: x, y, w, h ∈ 0..1."""
        self._free_mode = True
        self._layout = "free"
        widget.place(relx=x, rely=y, relwidth=w, relheight=h)

    def _add(self, widget: tk.Widget) -> tk.Widget:
        self._widgets.append(widget)
        if not self._free_mode:
            self._apply_layout()
        return widget

    def _apply_layout(self) -> None:
        count = len(self._widgets)
        if count == 0:
            return
        for column in range(8):
            self.body.columnconfigure(column, weight=0, uniform="")
        for row in range(64):
            self.body.rowconfigure(row, weight=0, uniform="")
        for widget in self._widgets:
            widget.grid_forget()

        if self._free_mode:
            return

        if self._layout == "row":
            for index, widget in enumerate(self._widgets):
                self.body.columnconfigure(index, weight=1, uniform="module")
                widget.grid(row=0, column=index, sticky="nsew", padx=3, pady=3)
            self.body.rowconfigure(0, weight=1)
            return

        if self._layout == "column":
            for index, widget in enumerate(self._widgets):
                self.body.rowconfigure(index, weight=1, uniform="module")
                widget.grid(row=index, column=0, sticky="nsew", padx=3, pady=3)
            self.body.columnconfigure(0, weight=1)
            return

        columns = max(1, round(math.sqrt(count)))
        for index, widget in enumerate(self._widgets):
            row, column = divmod(index, columns)
            self.body.rowconfigure(row, weight=1, uniform="module")
            self.body.columnconfigure(column, weight=1, uniform="module")
            widget.grid(row=row, column=column, sticky="nsew", padx=3, pady=3)

    # ----------------------------------------------------------------- жизнь
    def on_close(self, callback: Callable[[], None]) -> None:
        self._close_callbacks.append(callback)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for callback in list(self._close_callbacks):
            try:
                callback()
            except Exception:  # noqa: BLE001
                pass
        try:
            self.destroy()
        except tk.TclError:
            pass

    @property
    def closed(self) -> bool:
        return self._closed
