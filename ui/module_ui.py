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
        width: Optional[int] = None,
        compact: bool = False,
    ) -> None:
        super().__init__(parent)
        on_click = sandbox.guard(on_click)
        on_press = sandbox.guard(on_press)
        on_release = sandbox.guard(on_release)
        options = {}
        if width is not None:
            options["width"] = int(width)
        if compact:
            # ttk buttons take their font from a style, not from -font.
            ttk.Style(self).configure(
                "Compact.TButton", font=("Segoe UI", 9), padding=(3, 1)
            )
            options["style"] = "Compact.TButton"
        self.button = ttk.Button(self, text=text, command=on_click, **options)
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


class HullCalibrator(ttk.Frame):
    """Toggle-to-calibrate PawPrint positions with a 3D convex-hull distance.

    The widget has exactly two calibration buttons at the top: "Calibrate pos 1"
    and "Calibrate pos 2". Clicking one starts recording 3D angle points
    ``(angle_x, angle_y, angle_z)`` for that position; the label becomes
    "Stop pos N" and clicking it again stops the recording. Starting one
    position stops and stores the other, so the two positions are mutually
    exclusive.

    Under the buttons every connected PawPrint gets a compact chip with its
    indicator colour and an "include" checkbox. Only included devices are
    recorded and only they participate in the distance.

    Every connected PawPrint also gets its own dark 3D canvas (~180x180) in a
    grid. A canvas draws the angle-space axes (X/Y/Z from the origin), the
    device's convex hull for pos 1 in its indicator colour and for pos 2 in a
    greyish variant of that colour, the device's current angle point as a
    bright dot refreshed at ~20 Hz, and the projections of that point onto the
    base planes XY/XZ/YZ as hollow dots with thin dashed guide lines. While a
    position is recording its accumulating points are drawn as small live dots.
    The two labels below the grid show the aggregated signed distance, and every
    canvas caption carries the two per-device distances.

    Distance for one device and one position, against the hull ``H`` of the
    downsampled cloud (outward unit normals ``n_i``, plane offsets ``d_i``)::

        s_i   = n_i . q + d_i
        value = max_i s_i                    if every s_i <= 0 (q inside)
                min_{v in H.vertices} |q-v|  otherwise (q outside)

    So inside the hull the value is negative (deeper is lower), outside it is
    the positive distance to the nearest cloud/hull vertex.

    Aggregation over included devices calibrated for that position: if any
    value is positive, the total is the sum of only the positive values;
    otherwise it is the sum of the negative values. With no calibrated device
    (or no current frame) the distance is ``None`` and the label shows an en
    dash.
    """

    REFRESH_MS = 500
    UPDATE_MS = 50
    AXES = ("x", "y", "z")
    POSITIONS = ("pos1", "pos2")
    VIEW_SIZE = 180
    GRID_COLUMNS = 3
    AXIS_LENGTH = 127.0
    POSE_GREY = "#808080"
    OVERLAY_TAGS = ("current", "proj", "shadow")
    MAX_HULL_POINTS = 60
    MAX_DRAW_POINTS = 400
    INSIDE_TOL = 1e-6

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
        # key -> position -> raw cloud of (x, y, z) angle points
        self._clouds: dict[str, dict[str, list[tuple[float, float, float]]]] = {}
        # key -> position -> {"vertices", "facets", "triangles", "edges"}
        self._hulls: dict[str, dict[str, dict]] = {}
        self._recording: Optional[str] = None
        self._rec_points: dict[str, list[tuple[float, float, float]]] = {}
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
        self.grid_frame = ttk.Frame(self)
        self.grid_frame.pack(fill="both", expand=True, pady=(6, 0))
        self.canvases: dict[str, tk.Canvas] = {}
        self.captions: dict[str, ttk.Label] = {}
        self._cells: dict[str, ttk.Frame] = {}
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
        """Re-scan connected PawPrints, sample a recording and repaint canvases."""
        self._rebuild(force=True)
        if self._recording is not None:
            self._record_sample()
        self._redraw_canvases()
        self._update_labels()

    def _rebuild(self, force: bool = False) -> None:
        devices = self._pawprints()
        keys = sorted(devices)
        changed = keys != self._keys or (not keys and self._empty_label is None)
        if not changed and not force:
            return
        if changed:
            self._clear_cells()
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
                self._make_cell(key, devices[key])
            if not keys:
                self._empty_label = ttk.Label(
                    self.rows, text="none connected", foreground=DARK["muted"]
                )
                self._empty_label.pack(anchor="w")
        self._redraw_canvases()
        self._update_labels()

    def _make_cell(self, key: str, device) -> None:
        """One 3D graph per device: dark canvas plus a distance caption."""
        cell = ttk.Frame(self.grid_frame)
        row, column = divmod(len(self.canvases), self.GRID_COLUMNS)
        cell.grid(row=row, column=column, padx=(0, 8), pady=(0, 4), sticky="nw")
        canvas = tk.Canvas(
            cell,
            width=self.VIEW_SIZE,
            height=self.VIEW_SIZE,
            bg=DARK["panel"],
            highlightthickness=1,
            highlightbackground=DARK["border"],
            bd=0,
        )
        canvas.pack()
        caption = ttk.Label(
            cell,
            text=f"{key}\n{self._caption_text(key)}",
            foreground=DARK["muted"],
            font=("Segoe UI", 8),
            justify="left",
        )
        caption.pack(anchor="w")
        self._cells[key] = cell
        self.canvases[key] = canvas
        self.captions[key] = caption

    def _clear_cells(self) -> None:
        for cell in self._cells.values():
            cell.destroy()
        self._cells.clear()
        self.canvases.clear()
        self.captions.clear()

    def _make_row(self, key: str, device) -> None:
        row = ttk.Frame(self.rows)
        row.pack(side="left", padx=(0, 10), pady=1)

        color = int(getattr(device, "led_color", 1) or 1)
        swatch = tk.Canvas(
            row,
            width=16,
            height=16,
            bg=DARK["panel"],
            highlightthickness=1,
            highlightbackground=DARK["border"],
            bd=0,
        )
        swatch.create_rectangle(
            1, 1, 15, 15, outline="", fill=PAWPRINT_COLORS.get(color, "#888888")
        )
        swatch.pack(side="left", padx=(0, 4))

        include = ttk.Checkbutton(
            row,
            text="include",
            variable=self._vars[key],
            takefocus=False,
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
        self._rec_points = {}
        self._record_sample()
        self._refresh_buttons()
        self._redraw_canvases()
        self._update_labels()

    def _stop_calibration(self) -> None:
        """Stop recording, replace the clouds with hulls and notify the module."""
        position = self._recording
        if position is None:
            return
        self._record_sample()
        self._recording = None
        self._refresh_buttons()
        included = set(self.included_keys())
        changed = False
        for key, points in self._rec_points.items():
            if key not in included or not points:
                continue
            cloud = list(points)
            self._clouds.setdefault(key, {})[position] = cloud
            self._hulls.setdefault(key, {})[position] = self._convex_hull(cloud)
            changed = True
        self._rec_points = {}
        self._redraw_canvases()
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
            point = (angles["x"], angles["y"], angles["z"])
            self._rec_points.setdefault(key, []).append(point)

    def ranges(self) -> dict[str, dict[str, list[tuple[float, float, float]]]]:
        """Copy of the raw clouds: key -> {"pos1": [(x, y, z), ...], "pos2": [...]}."""
        return {
            key: {
                position: [(float(x), float(y), float(z)) for x, y, z in points]
                for position, points in positions.items()
            }
            for key, positions in self._clouds.items()
        }

    # --------------------------------------------------------------- дистанция
    @classmethod
    def _hull_distance(cls, point, hull: dict) -> Optional[float]:
        """Signed distance from ``point`` to a hull built by ``_convex_hull``."""
        vertices = hull.get("vertices") or []
        if not vertices:
            return None
        qx, qy, qz = float(point[0]), float(point[1]), float(point[2])
        facets = hull.get("facets") or []
        if facets:
            inside = True
            nearest_plane: Optional[float] = None
            for nx, ny, nz, offset in facets:
                signed = nx * qx + ny * qy + nz * qz + offset
                if signed > cls.INSIDE_TOL:
                    inside = False
                    break
                if nearest_plane is None or signed > nearest_plane:
                    nearest_plane = signed
            if inside:
                return min(0.0, float(nearest_plane or 0.0))
        nearest: Optional[float] = None
        for vx, vy, vz in vertices:
            dx = qx - vx
            dy = qy - vy
            dz = qz - vz
            distance = math.sqrt(dx * dx + dy * dy + dz * dz)
            if nearest is None or distance < nearest:
                nearest = distance
        return float(nearest) if nearest is not None else None

    def distance(self, position: str) -> Optional[float]:
        """Aggregated distance for "pos1"/"pos2", or None when not calibrated."""
        if position not in self.POSITIONS:
            return None
        values = []
        for key in self.included_keys():
            angles = self._angles_for(key)
            hull = self._hulls.get(key, {}).get(position)
            if angles is None or hull is None:
                continue
            point = (angles["x"], angles["y"], angles["z"])
            value = self._hull_distance(point, hull)
            if value is not None:
                values.append(value)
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

    def _device_distance(
        self, key: str, position: str, included: Optional[set[str]] = None
    ) -> Optional[float]:
        """Signed hull distance for one device (display only, same math)."""
        if position not in self.POSITIONS:
            return None
        if included is None:
            included = set(self.included_keys())
        if key not in included:
            return None
        angles = self._angles_for(key)
        hull = self._hulls.get(key, {}).get(position)
        if angles is None or hull is None:
            return None
        return self._hull_distance((angles["x"], angles["y"], angles["z"]), hull)

    def _caption_text(self, key: str, included: Optional[set[str]] = None) -> str:
        """Distances of one device for both positions, as a caption line."""
        parts = []
        for position in self.POSITIONS:
            value = self._device_distance(key, position, included)
            number = "–" if value is None else f"{value:.1f}"
            parts.append(f"pos {position[-1]}: {number}")
        return "    ".join(parts)

    def _update_labels(self) -> None:
        values = self.distances()
        self.pos1_label.configure(text=self._distance_text("pos1", values["pos1"]))
        self.pos2_label.configure(text=self._distance_text("pos2", values["pos2"]))
        included = set(self.included_keys())
        for key, caption in self.captions.items():
            caption.configure(text=f"{key}\n{self._caption_text(key, included)}")

    def _on_inclusion_changed(self) -> None:
        self._redraw_canvases()
        self._update_labels()
        self._notify()

    def _notify(self) -> None:
        if self.on_change is not None:
            self.on_change()

    # ------------------------------------------------------------ отрисовка 3D
    @classmethod
    def _canvas_size(cls, canvas: tk.Canvas) -> tuple[int, int]:
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1:
            width = int(float(canvas.cget("width")) or cls.VIEW_SIZE)
        if height <= 1:
            height = int(float(canvas.cget("height")) or cls.VIEW_SIZE)
        return width, height

    @staticmethod
    def _project(point, width: int, height: int) -> tuple[float, float]:
        """Isometric projection of an angle point scaled to the canvas."""
        scale = min(width, height) * 0.22
        x = point[0] / 128.0
        y = point[1] / 128.0
        z = point[2] / 128.0
        iso_x = (x - y) * 0.8660254037844386
        iso_y = (x + y) * 0.5 - z
        return width / 2.0 + iso_x * scale, height / 2.0 + iso_y * scale

    def _color_for(self, key: str) -> str:
        device = self.engine.get_pawprint(key) if self.engine is not None else None
        color = int(getattr(device, "led_color", 1) or 1)
        return PAWPRINT_COLORS.get(color, "#888888")

    @staticmethod
    def _rgb(color: str) -> tuple[int, int, int]:
        value = str(color).lstrip("#")
        return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)

    @classmethod
    def _blend(cls, first: str, second: str, amount: float) -> str:
        """Mix two ``#rrggbb`` colours: 0.0 keeps ``first``, 1.0 gives ``second``."""
        amount = max(0.0, min(1.0, float(amount)))
        a, b = cls._rgb(first), cls._rgb(second)
        mixed = [int(round(a[i] + (b[i] - a[i]) * amount)) for i in range(3)]
        return "#{:02x}{:02x}{:02x}".format(*mixed)

    def _pose_color(self, key: str, position: str) -> str:
        """pos 1 in the device colour, pos 2 a greyish variant of it."""
        base = self._color_for(key)
        if position == "pos2":
            return self._blend(base, self.POSE_GREY, 0.45)
        return base

    def _redraw_canvases(self) -> None:
        """Rebuild each per-device graph: axes, both hulls, live points, overlay."""
        if not self._alive:
            return
        included = set(self.included_keys())
        for key, canvas in self.canvases.items():
            canvas.delete("all")
            width, height = self._canvas_size(canvas)
            if width <= 2 or height <= 2:
                continue
            self._draw_axes(canvas, width, height)
            if key not in included:
                continue
            for position in self.POSITIONS:
                hull = self._hulls.get(key, {}).get(position)
                if hull is None:
                    continue
                self._draw_wireframe(
                    canvas,
                    hull,
                    self._pose_color(key, position),
                    width,
                    height,
                    tags=("hull", position),
                )
            if self._recording is not None:
                self._draw_points(
                    canvas,
                    self._rec_points.get(key, []),
                    self._pose_color(key, self._recording),
                    width,
                    height,
                    tags=("live", f"live_{self._recording}"),
                )
            self._draw_current(key, canvas, width, height)

    def _redraw_overlay(self) -> None:
        """Fast 20 Hz update: only the current point and its plane projections."""
        if not self._alive:
            return
        included = set(self.included_keys())
        for key, canvas in self.canvases.items():
            if key not in included:
                continue
            for tag in self.OVERLAY_TAGS:
                canvas.delete(tag)
            width, height = self._canvas_size(canvas)
            if width <= 2 or height <= 2:
                continue
            self._draw_current(key, canvas, width, height)

    def _draw_axes(self, canvas, width: int, height: int) -> None:
        """Angle-space X/Y/Z axes drawn from the origin, with labels."""
        ox, oy = self._project((0.0, 0.0, 0.0), width, height)
        tips = (
            ("X", (self.AXIS_LENGTH, 0.0, 0.0)),
            ("Y", (0.0, self.AXIS_LENGTH, 0.0)),
            ("Z", (0.0, 0.0, self.AXIS_LENGTH)),
        )
        for name, point in tips:
            tx, ty = self._project(point, width, height)
            canvas.create_line(
                ox, oy, tx, ty, fill=DARK["muted"], width=1, tags=("axis",)
            )
            dx, dy = tx - ox, ty - oy
            length = math.hypot(dx, dy) or 1.0
            canvas.create_text(
                tx + dx / length * 7.0,
                ty + dy / length * 7.0,
                text=name,
                fill=DARK["muted"],
                font=("Segoe UI", 8),
                tags=("axis", "axis_label"),
            )

    def _draw_points(
        self, canvas, points, color: str, width: int, height: int, tags=("live",)
    ) -> None:
        if not points:
            return
        step = max(1, math.ceil(len(points) / self.MAX_DRAW_POINTS))
        for point in points[::step]:
            x, y = self._project(point, width, height)
            canvas.create_oval(
                x - 1.5, y - 1.5, x + 1.5, y + 1.5, fill=color, outline="", tags=tags
            )

    def _draw_wireframe(
        self, canvas, hull: dict, color: str, width: int, height: int, tags=("hull",)
    ) -> None:
        vertices = hull.get("vertices") or []
        for first, second in hull.get("edges") or []:
            x1, y1 = self._project(vertices[first], width, height)
            x2, y2 = self._project(vertices[second], width, height)
            canvas.create_line(x1, y1, x2, y2, fill=color, width=1, tags=tags)

    def _draw_current(self, key: str, canvas, width: int, height: int) -> None:
        """Bright current point and its hollow projections onto XY/XZ/YZ."""
        angles = self._angles_for(key)
        if angles is None:
            return
        x, y, z = angles["x"], angles["y"], angles["z"]
        base = self._color_for(key)
        bright = self._blend(base, "#ffffff", 0.55)
        cx, cy = self._project((x, y, z), width, height)
        for plane, point in (
            ("xy", (x, y, 0.0)),
            ("xz", (x, 0.0, z)),
            ("yz", (0.0, y, z)),
        ):
            px, py = self._project(point, width, height)
            canvas.create_line(
                cx,
                cy,
                px,
                py,
                fill=DARK["muted"],
                width=1,
                dash=(2, 3),
                tags=("shadow", f"shadow_{plane}"),
            )
            canvas.create_oval(
                px - 2,
                py - 2,
                px + 2,
                py + 2,
                outline=base,
                fill="",
                width=1,
                tags=("proj", f"proj_{plane}"),
            )
        canvas.create_oval(
            cx - 3.5,
            cy - 3.5,
            cx + 3.5,
            cy + 3.5,
            fill=bright,
            outline="",
            tags=("current",),
        )

    # ------------------------------------------------------------------- hull
    @classmethod
    def _downsample(cls, points, limit: Optional[int] = None) -> list[tuple[float, float, float]]:
        """At most ``limit`` points: six extremes, then evenly spaced others."""
        limit = cls.MAX_HULL_POINTS if limit is None else max(6, int(limit))
        unique: list[tuple[float, float, float]] = []
        seen = set()
        for point in points:
            try:
                value = (float(point[0]), float(point[1]), float(point[2]))
            except (TypeError, ValueError, IndexError):
                continue
            if value not in seen:
                seen.add(value)
                unique.append(value)
        if len(unique) <= limit:
            return unique

        selected: set[int] = set()
        for axis in range(3):
            for sign in (1.0, -1.0):
                best_index: Optional[int] = None
                best_value: Optional[float] = None
                for index, point in enumerate(unique):
                    value = sign * point[axis]
                    if best_value is None or value > best_value:
                        best_value = value
                        best_index = index
                if best_index is not None:
                    selected.add(best_index)

        remaining = [index for index in range(len(unique)) if index not in selected]
        need = max(0, limit - len(selected))
        if need >= len(remaining):
            selected.update(remaining)
        elif need == 1:
            selected.add(remaining[len(remaining) // 2])
        elif need > 1:
            for step in range(need):
                index = int(round(step * (len(remaining) - 1) / (need - 1)))
                selected.add(remaining[index])
        return [unique[index] for index in sorted(selected)]

    @classmethod
    def _convex_hull(cls, points, limit: Optional[int] = None) -> dict:
        """Brute-force 3D convex hull of the downsampled cloud.

        Every triple whose plane has all other points on one side becomes a
        facet triangle; duplicate planes are kept once in ``facets`` (used for
        inside/outside tests) while all triangles feed the wireframe ``edges``.
        """
        vertices = cls._downsample(points, limit)
        hull: dict = {"vertices": vertices, "facets": [], "triangles": [], "edges": []}
        count = len(vertices)
        if count < 4:
            return hull

        tolerance = 1e-6
        planes = set()
        edges = set()
        triangles: list[tuple[int, int, int]] = []
        facets: list[tuple[float, float, float, float]] = []
        for first in range(count - 2):
            ax, ay, az = vertices[first]
            for second in range(first + 1, count - 1):
                bx, by, bz = vertices[second]
                ux, uy, uz = bx - ax, by - ay, bz - az
                for third in range(second + 1, count):
                    cx, cy, cz = vertices[third]
                    vx, vy, vz = cx - ax, cy - ay, cz - az
                    nx = uy * vz - uz * vy
                    ny = uz * vx - ux * vz
                    nz = ux * vy - uy * vx
                    norm = math.sqrt(nx * nx + ny * ny + nz * nz)
                    if norm < 1e-12:
                        continue
                    nx, ny, nz = nx / norm, ny / norm, nz / norm
                    offset = -(nx * ax + ny * ay + nz * az)
                    positive = False
                    negative = False
                    for px, py, pz in vertices:
                        signed = nx * px + ny * py + nz * pz + offset
                        if signed > tolerance:
                            positive = True
                        elif signed < -tolerance:
                            negative = True
                        if positive and negative:
                            break
                    if positive and negative:
                        continue
                    if not positive and not negative:
                        # All points are (nearly) coplanar: no 3D facet.
                        continue
                    if positive:
                        nx, ny, nz = -nx, -ny, -nz
                        offset = -offset
                    key = (round(nx, 6), round(ny, 6), round(nz, 6), round(offset, 6))
                    if key not in planes:
                        planes.add(key)
                        facets.append((nx, ny, nz, offset))
                    triangles.append((first, second, third))
                    edges.add((first, second))
                    edges.add((first, third))
                    edges.add((second, third))

        hull["facets"] = facets
        hull["triangles"] = triangles
        hull["edges"] = sorted(edges)
        return hull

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
            self._redraw_canvases()
        else:
            self._redraw_overlay()
        self._update_labels()

    def destroy(self) -> None:
        self._alive = False
        super().destroy()


class SeekableProgressbar(ttk.Progressbar):
    """Determinate progressbar that can be clicked and dragged to seek.

    It behaves like a normal ``ttk.Progressbar`` for modules that only call
    ``configure(value=...)``, and additionally reports a position in 0..1
    through ``on_seek(fraction)`` (press and every drag step) and
    ``on_seek_done(fraction)`` (release). ``set(value)`` accepts the usual
    0..100 percentage, ``seek(fraction)`` drives the widget programmatically
    and ``fraction`` exposes the current position as 0..1.
    """

    def __init__(
        self,
        parent,
        length: int = 400,
        maximum: float = 100,
        on_seek: Optional[Callable[[float], None]] = None,
        on_seek_done: Optional[Callable[[float], None]] = None,
    ) -> None:
        super().__init__(
            parent, length=length, maximum=maximum, mode="determinate"
        )
        self.on_seek = sandbox.guard(on_seek)
        self.on_seek_done = sandbox.guard(on_seek_done)
        self._dragging = False
        self.bind("<Button-1>", self._on_seek_press, add="+")
        self.bind("<B1-Motion>", self._on_seek_drag, add="+")
        self.bind("<ButtonRelease-1>", self._on_seek_release, add="+")

    # ------------------------------------------------------------------ seeking
    @property
    def fraction(self) -> float:
        maximum = float(self.cget("maximum")) or 100.0
        return max(0.0, min(1.0, float(self.cget("value")) / maximum))

    def set(self, value: float) -> None:
        """Set the bar from a 0..100 percentage (like ``configure(value=…)``)."""
        percent = max(0.0, min(100.0, float(value)))
        maximum = float(self.cget("maximum")) or 100.0
        self.configure(value=percent * maximum / 100.0)

    def seek(self, fraction: float, notify: bool = True) -> None:
        """Move the bar to ``fraction`` (0..1), optionally calling ``on_seek``."""
        fraction = max(0.0, min(1.0, float(fraction)))
        maximum = float(self.cget("maximum")) or 100.0
        self.configure(value=fraction * maximum)
        if notify and self.on_seek is not None:
            self.on_seek(fraction)

    def _fraction_at(self, x: float, width: Optional[int] = None) -> float:
        if width is None:
            width = self.winfo_width()
        if width <= 1:
            # Unmapped widget (or tests): fall back to the requested length.
            width = int(float(self.cget("length")) or 1)
        return max(0.0, min(1.0, float(x) / max(1, width)))

    def _on_seek_press(self, event) -> None:
        self._dragging = True
        self.seek(self._fraction_at(event.x))

    def _on_seek_drag(self, event) -> None:
        if not self._dragging:
            return
        self.seek(self._fraction_at(event.x))

    def _on_seek_release(self, event) -> None:
        if not self._dragging:
            return
        self._dragging = False
        fraction = self._fraction_at(event.x)
        self.seek(fraction, notify=False)
        if self.on_seek_done is not None:
            self.on_seek_done(fraction)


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

    def paw_hull_calibrator(self, caption: str = "", **kwargs) -> HullCalibrator:
        return self._add(
            HullCalibrator(self.body, engine=self.engine, caption=caption, **kwargs)
        )

    def group(
        self, caption: str = "", layout: str = "column", compact: bool = False
    ) -> "ModuleGroup":
        """Container with the same factories, one cell in the parent layout."""
        return self._add(
            ModuleGroup(
                self.body,
                caption=caption,
                engine=self.engine,
                layout=layout,
                compact=compact,
            )
        )

    def label(self, text: str, **kwargs) -> ttk.Label:
        """Text row; ``muted=True`` renders it in the dim caption colour."""
        if kwargs.pop("muted", False):
            kwargs.setdefault("foreground", DARK["muted"])
        return self._add(ttk.Label(self.body, text=text, **kwargs))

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

    def progress(
        self,
        length: int = 400,
        maximum: float = 100,
        on_seek: Optional[Callable[[float], None]] = None,
        on_seek_done: Optional[Callable[[float], None]] = None,
    ) -> SeekableProgressbar:
        """Seekable determinate progress bar, e.g. for playback position.

        Without callbacks it is an ordinary progressbar; with ``on_seek`` a
        click or drag on the bar reports its position in 0..1.
        """
        widget = SeekableProgressbar(
            self.body,
            length=length,
            maximum=maximum,
            on_seek=on_seek,
            on_seek_done=on_seek_done,
        )
        return self._add(widget)

    def scroll(self, height: int = 280) -> "ModuleScroll":
        """Scrollable column: canvas + inner frame + vertical scrollbar."""
        return self._add(ModuleScroll(self.body, height=height, engine=self.engine))

    def file_tree(self, tree, on_file=None) -> "FileTree":
        """Collapsible file tree over the nested ``tree`` structure."""
        return self._add(FileTree(self.body, tree, on_file=on_file))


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
        compact: bool = False,
    ) -> None:
        padding = 2 if compact else 4
        super().__init__(
            parent,
            bg=DARK["bg"],
            highlightbackground=DARK["border"],
            highlightthickness=1,
            bd=0,
            padx=padding,
            pady=padding,
        )
        self.engine = engine
        self._compact = bool(compact)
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
                if self._compact:
                    # Compact rows keep labels/buttons at their natural width
                    # and let a progressbar take the remaining space.
                    widget.pack(
                        side="left",
                        fill="x",
                        expand=isinstance(widget, ttk.Progressbar),
                        padx=1,
                        pady=0,
                    )
                else:
                    widget.pack(side="left", fill="both", expand=True, padx=2, pady=2)
        else:
            for widget in self._widgets:
                pad = 1 if self._compact else 2
                widget.pack(fill="x", padx=pad, pady=pad)


class ModuleScroll(ttk.Frame, ModuleFactories):
    """One cell that scrolls vertically, with widget factories inside.

    The viewport is a ``tk.Canvas``; a regular frame is embedded into it and all
    widgets created through the usual factories (``button``, ``label``, ...) go
    into that inner frame. A vertical scrollbar is attached and the mouse wheel
    scrolls the board without giving up the wheel on the page.
    """

    WHEEL_UNITS = 3

    def __init__(self, parent, height: int = 280, engine=None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.canvas = tk.Canvas(
            self,
            height=height,
            bg=DARK["panel"],
            highlightthickness=1,
            highlightbackground=DARK["border"],
            bd=0,
        )
        self.scrollbar = ttk.Scrollbar(
            self, orient="vertical", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set, yscrollincrement=20)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        self.inner = tk.Frame(self.canvas, bg=DARK["bg"])
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.body = self.inner
        self._widgets: list = []
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        bind_wheel(self.canvas, self._on_wheel)

    # ------------------------------------------------------------------ геометрия
    def _on_inner_configure(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self._window, width=max(1, event.width))

    def _on_wheel(self, step: float) -> None:
        self.canvas.yview_scroll(int(-step * self.WHEEL_UNITS), "units")

    # -------------------------------------------------------------------- widgets
    def _add(self, widget):
        self._widgets.append(widget)
        widget.pack(fill="x", padx=4, pady=1)
        self._bind_wheel(widget)
        return widget

    def _bind_wheel(self, widget) -> None:
        """Wheel anywhere on the board scrolls it, including nested widgets."""
        bind_wheel(widget, self._on_wheel)
        for child in widget.winfo_children():
            self._bind_wheel(child)

    def clear(self) -> None:
        """Remove every widget from the scrolling board."""
        for widget in self._widgets:
            widget.destroy()
        self._widgets.clear()
        self.canvas.configure(scrollregion=(0, 0, 0, 0))
        self.canvas.yview_moveto(0.0)


class FileTree(ModuleScroll):
    """Collapsible file tree in a dark, scrollable viewport.

    ``tree`` is a nested list of dicts::

        {"name": "Folder", "path": "C:/files", "is_dir": True,
         "children": [...]}
        {"name": "file.hwl", "path": "C:/files/file.hwl", "is_dir": False}

    Directories render as a ``▸``/``▾`` row and toggle their children when
    clicked; files render with an icon (``♪`` for ``.hwl``) and call
    ``sandbox.guard(on_file)(path)``. Only the root level is built up front and
    a directory builds its children on the first expansion, so a library with
    thousands of files stays responsive.

    The scrollable viewport is the same one ``ModuleScroll`` uses: a canvas,
    an inner frame and a vertical scrollbar, with the mouse wheel scrolling the
    tree. ``nodes()`` maps every built path to its clickable row widget for
    tests, while ``expand(path)`` / ``collapse(path)`` drive the tree
    programmatically and ``refresh(tree)`` replaces the data.
    """

    WHEEL_UNITS = 3
    INDENT = 14
    ARROW_CLOSED = "▸"
    ARROW_OPEN = "▾"
    FILE_ICONS = {".hwl": "♪"}
    DEFAULT_ICON = "▫"

    def __init__(self, parent, tree, on_file=None) -> None:
        super().__init__(parent, height=240)
        self.on_file = sandbox.guard(on_file)
        self._tree_data: list[dict] = []
        self._index: dict[str, dict] = {}
        self._nodes: dict[str, tk.Frame] = {}
        self._wrappers: dict[str, tk.Frame] = {}
        self._containers: dict[str, tk.Frame] = {}
        self._arrows: dict[str, tk.Label] = {}
        self._labels: dict[str, tk.Label] = {}
        self._expanded: set[str] = set()
        self._built: set[str] = set()
        self._built_children: set[str] = set()
        self.refresh(tree)

    # ------------------------------------------------------------------ данные
    def refresh(self, tree) -> None:
        """Replace the data and rebuild the visible root level."""
        for child in list(self.inner.winfo_children()):
            child.destroy()
        self._tree_data = []
        self._index.clear()
        self._nodes.clear()
        self._wrappers.clear()
        self._containers.clear()
        self._arrows.clear()
        self._labels.clear()
        self._expanded.clear()
        self._built.clear()
        self._built_children.clear()
        self._tree_data = self._index_tree(tree, None, 0)
        for record in self._tree_data:
            self._build_node(record)
        self.canvas.yview_moveto(0.0)
        self._update_scrollregion()
        # The canvas may not have its final width yet (the window is often
        # still being built); fix the geometry on the next idle pass.
        self.after_idle(self._update_scrollregion)

    def _index_tree(self, nodes, parent: Optional[str], depth: int) -> list[dict]:
        """Flatten the nested dicts into records linked by parent path."""
        records: list[dict] = []
        if not isinstance(nodes, (list, tuple)):
            return records
        for raw in nodes:
            if not isinstance(raw, dict):
                continue
            path = str(raw.get("path") or raw.get("name") or "")
            if not path or path in self._index:
                continue
            name = str(raw.get("name") or path.replace("\\", "/").rsplit("/", 1)[-1])
            is_dir = bool(raw.get("is_dir", bool(raw.get("children"))))
            record = {
                "name": name,
                "path": path,
                "is_dir": is_dir,
                "children": [],
                "parent": parent,
                "depth": depth,
            }
            self._index[path] = record
            if is_dir:
                record["children"] = self._index_tree(
                    raw.get("children") or [], path, depth + 1
                )
            records.append(record)
        return records

    # ------------------------------------------------------------------- строки
    def _build_node(self, record: dict) -> None:
        """Create one clickable row (and, for a directory, its child frame)."""
        path = record["path"]
        if path in self._built:
            return
        parent = record["parent"]
        if parent is None:
            container = self.inner
        else:
            container = self._containers.get(parent)
            if container is None:
                return
        wrapper = tk.Frame(container, bg=DARK["bg"])
        wrapper.pack(fill="x")
        row = tk.Frame(wrapper, bg=DARK["bg"], cursor="hand2")
        row.pack(
            fill="x", padx=(int(record["depth"]) * self.INDENT + 2, 4), pady=1
        )
        arrow_text = self.ARROW_CLOSED if record["is_dir"] else self._icon(record["name"])
        arrow = tk.Label(
            row,
            text=arrow_text,
            width=2,
            anchor="center",
            bg=DARK["bg"],
            fg=DARK["muted"],
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        arrow.pack(side="left")
        label = tk.Label(
            row,
            text=record["name"],
            anchor="w",
            bg=DARK["bg"],
            fg=DARK["fg"],
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        label.pack(side="left", fill="x", expand=True)
        for widget in (row, arrow, label):
            widget.bind("<Button-1>", lambda _event, p=path: self._click(p))
        self._bind_wheel(row)

        self._wrappers[path] = wrapper
        self._nodes[path] = row
        self._arrows[path] = arrow
        self._labels[path] = label
        self._built.add(path)
        if record["is_dir"]:
            self._containers[path] = tk.Frame(wrapper, bg=DARK["bg"])

    def _icon(self, name: str) -> str:
        suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
        return self.FILE_ICONS.get(suffix, self.DEFAULT_ICON)

    def _click(self, path: str) -> None:
        record = self._index.get(path)
        if record is None:
            return
        if record["is_dir"]:
            self._toggle(path)
        elif self.on_file is not None:
            self.on_file(path)

    # --------------------------------------------------------------- раскрытие
    def _toggle(self, path: str) -> None:
        if path in self._expanded:
            self.collapse(path)
        else:
            self.expand(path)

    def expand(self, path: str) -> None:
        """Expand a directory, creating and packing its direct children."""
        record = self._index.get(path)
        if record is None or not record["is_dir"]:
            return
        for ancestor in self._ancestors(path):
            if ancestor["is_dir"]:
                self._expand_only(ancestor["path"])
        self._expand_only(path)
        self._update_scrollregion()

    def collapse(self, path: str) -> None:
        """Hide a directory and drop its built descendants from ``nodes()``."""
        record = self._index.get(path)
        if record is None or not record["is_dir"]:
            return
        self._expanded.discard(path)
        self._set_arrow(path, False)
        container = self._containers.get(path)
        if container is not None:
            container.pack_forget()
        for child in record["children"]:
            self._destroy_node(child["path"])
        self._built_children.discard(path)
        self._update_scrollregion()

    def _expand_only(self, path: str) -> None:
        record = self._index.get(path)
        if record is None or not record["is_dir"]:
            return
        if not self._ensure_node(path):
            return
        if path not in self._expanded:
            self._expanded.add(path)
            self._set_arrow(path, True)
            self._build_children(path)
        container = self._containers.get(path)
        if container is not None and container.winfo_manager() != "pack":
            container.pack(fill="x")

    def _ensure_node(self, path: str) -> bool:
        """Make sure ``path`` and all its ancestors have row widgets."""
        if path in self._built:
            return True
        record = self._index.get(path)
        if record is None:
            return False
        parent = record["parent"]
        if parent is None:
            return False
        if not self._ensure_node(parent):
            return False
        if parent not in self._built_children:
            self._build_children(parent)
        if path not in self._built:
            self._build_node(record)
        return path in self._built

    def _build_children(self, path: str) -> None:
        if path in self._built_children:
            return
        record = self._index.get(path)
        container = self._containers.get(path)
        if record is None or container is None:
            return
        for child in record["children"]:
            self._build_node(child)
        self._built_children.add(path)

    def _destroy_node(self, path: str) -> None:
        record = self._index.get(path)
        if record is None:
            return
        for child in record["children"]:
            self._destroy_node(child["path"])
        wrapper = self._wrappers.pop(path, None)
        if wrapper is not None:
            try:
                wrapper.destroy()
            except tk.TclError:
                pass
        self._nodes.pop(path, None)
        self._containers.pop(path, None)
        self._arrows.pop(path, None)
        self._labels.pop(path, None)
        self._built.discard(path)
        self._expanded.discard(path)
        self._built_children.discard(path)

    def _set_arrow(self, path: str, expanded: bool) -> None:
        arrow = self._arrows.get(path)
        if arrow is not None:
            arrow.configure(
                text=self.ARROW_OPEN if expanded else self.ARROW_CLOSED
            )

    def _ancestors(self, path: str) -> list[dict]:
        """Parent records from the root down to the parent of ``path``."""
        chain: list[dict] = []
        record = self._index.get(path)
        parent = record["parent"] if record is not None else None
        while parent is not None:
            record = self._index.get(parent)
            if record is None:
                break
            chain.append(record)
            parent = record["parent"]
        chain.reverse()
        return chain

    # --------------------------------------------------------------- публичное
    def nodes(self) -> dict[str, tk.Frame]:
        """Built path -> clickable row widget (collapsed subtrees are dropped).

        Geometry is flushed first so the rows are clickable immediately, even
        when the window has not been mapped yet (as in the smoke tests).
        """
        self._update_scrollregion()
        return dict(self._nodes)

    def is_expanded(self, path: str) -> bool:
        return path in self._expanded

    def _update_scrollregion(self) -> None:
        try:
            width = self.canvas.winfo_width()
            if width <= 1:
                # The window is still being built (or is not mapped, as in
                # tests): give the rows a usable width until the canvas is
                # configured for real.
                width = 400
            self.inner.configure(width=width)
            self.canvas.itemconfigure(self._window, width=width)
            self.inner.update_idletasks()
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        except tk.TclError:
            pass

    def _on_canvas_configure(self, event) -> None:
        """Keep the inner frame as wide as the viewport and refresh geometry."""
        super()._on_canvas_configure(event)
        self._update_scrollregion()


class ModuleWindow(tk.Toplevel, ModuleFactories):
    """Окно модуля: набор виджетов и раскладка.

    Closing the window (title bar or ``close()``) stops the module session
    through ``on_stop_session``. A close driven by the session itself (the
    engine or ``ModuleHost``) is marked with ``_closing_from_session`` first,
    so it never asks the engine to stop the session a second time.
    """

    def __init__(
        self,
        engine,
        title: str = "Module",
        size: tuple[int, int] = (360, 360),
        on_stop_session: Optional[Callable[[], None]] = None,
    ) -> None:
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
        self._row_weights: dict[tk.Widget, int] = {}
        self._layout = "grid"
        self._free_mode = False
        self._closed = False
        self._close_callbacks: list[Callable[[], None]] = []
        self._on_stop_session = on_stop_session
        self._stop_requested = False
        self._closing_from_session = False
        self.protocol("WM_DELETE_WINDOW", self.close)

    # --------------------------------------------------------------- группы
    def group(
        self, caption: str = "", layout: str = "column", compact: bool = False
    ) -> ModuleGroup:
        widget = ModuleGroup(
            self.body,
            caption=caption,
            engine=self.engine,
            layout=layout,
            compact=compact,
        )
        self._add(widget)
        return widget

    def add_row(self, widget: tk.Widget, weight: int = 0) -> tk.Widget:
        """Place a widget as a column row with an explicit grid row weight.

        ``weight=0`` keeps a compact header at its natural height, ``weight=1``
        makes a tree/board take all remaining vertical space. The widget may
        already have been added through a factory; it is not duplicated.
        """
        if widget not in self._widgets:
            self._widgets.append(widget)
        self._row_weights[widget] = max(0, int(weight))
        if not self._free_mode:
            self._apply_layout()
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
            custom = bool(self._row_weights)
            for index, widget in enumerate(self._widgets):
                if custom:
                    # Explicit add_row() weights: compact headers stay at
                    # their natural height while the last row takes the rest.
                    self.body.rowconfigure(
                        index, weight=self._row_weights.get(widget, 1), uniform=""
                    )
                    widget.grid(row=index, column=0, sticky="nsew", padx=3, pady=2)
                else:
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
        """Close the window; a user close also stops the module session.

        ``ModuleApp.close_windows`` sets ``_closing_from_session`` before it
        calls this method, because the session is already being stopped. In
        that case the stop callback is skipped, which keeps the shutdown path
        from recursing back into the engine.
        """
        if self._closed:
            return
        self._closed = True
        if (
            self._on_stop_session is not None
            and not self._closing_from_session
            and not self._stop_requested
        ):
            self._stop_requested = True
            try:
                self._on_stop_session()
            except Exception:  # noqa: BLE001 - closing must never raise
                pass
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
