"""Окно симулятора: виртуальный Coyote и PawPrint с ручным управлением."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .main_window import DARK, ColorButton, PulseScope
from .widgets import bind_wheel


class SimulatorWindow(tk.Toplevel):
    """Управление виртуальными устройствами, когда железа нет.

    The window owns the simulator: opening it enables the simulator, closing it
    stops the simulator and the running module session, and a simulator stopped
    elsewhere (``engine.disable_simulator()``) makes the open window close on the
    next poll instead of showing stale controls.
    """

    POLL_MS = 50

    def __init__(self, master, engine) -> None:
        super().__init__(master)
        self.engine = engine
        self.title("DG-LAB simulator")
        self.geometry("620x620")
        self.minsize(520, 500)
        self.configure(bg=DARK["bg"])

        self._scope_seq = -1
        self._paw_blocks: dict[str, dict] = {}
        self._poll_job = None
        self._closed = False

        style = ttk.Style(self)
        style.configure("Sim.TLabelframe", background=DARK["bg"], bordercolor=DARK["border"])
        style.configure("Sim.TLabelframe.Label", background=DARK["bg"], foreground=DARK["muted"])

        bar = ttk.Frame(self, padding=(10, 8))
        bar.pack(fill="x")
        self.toggle_button = ttk.Button(
            bar, text="Enable simulation", command=self._toggle
        )
        self.toggle_button.pack(side="left")
        self.status_var = tk.StringVar(value="disabled")
        ttk.Label(bar, textvariable=self.status_var, foreground=DARK["muted"]).pack(
            side="left", padx=(10, 0)
        )

        self.body = ttk.Frame(self, padding=(10, 0, 10, 10))
        self.body.pack(fill="both", expand=True)

        # The window *is* the simulator UI: never open it in the disabled state.
        if not self.engine.simulator_active:
            self.engine.enable_simulator(2)

        self._build()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._schedule_poll()

    # ------------------------------------------------------------------ сборка
    def _toggle(self) -> None:
        """Enable the simulation or stop it by closing the window."""
        if self._closed:
            return
        if self.engine.simulator_active:
            self.close()
            return
        self.engine.enable_simulator(2)
        self._build()

    def _build(self) -> None:
        if self._closed:
            return
        for child in self.body.winfo_children():
            child.destroy()
        self._paw_blocks.clear()
        self._scope_seq = -1

        active = self.engine.simulator_active
        self.toggle_button.configure(text="Disable simulation" if active else "Enable simulation")
        self.status_var.set("enabled" if active else "disabled")
        if not active or self.engine.coyote is None:
            ttk.Label(
                self.body,
                text="Simulation is off.",
                foreground=DARK["muted"],
            ).pack(anchor="w", pady=10)
            return

        self._build_coyote()
        for key in sorted(self.engine.sim_pawprints):
            self._build_pawprint(key)

    def _build_coyote(self) -> None:
        coyote = self.engine.coyote
        if self._closed or coyote is None:
            return
        frame = ttk.LabelFrame(self.body, text="Coyote (virtual)", padding=8)
        frame.pack(fill="x", pady=(0, 8))

        head = ttk.Frame(frame)
        head.pack(fill="x")
        self.coyote_info = tk.StringVar(value="")
        ttk.Label(head, textvariable=self.coyote_info, foreground=DARK["muted"]).pack(side="left")

        scopes = ttk.Frame(frame)
        scopes.pack(fill="x", pady=(6, 0))
        left = ttk.Frame(scopes)
        left.pack(side="left", fill="x", expand=True)
        right = ttk.Frame(scopes)
        right.pack(side="left", fill="x", expand=True)

        for channel, parent in (("A", left), ("B", right)):
            row = ttk.Frame(parent)
            row.pack(fill="x")
            ttk.Label(row, text=channel, width=2, font=("Segoe UI", 11, "bold")).pack(side="left")
            value_label = ttk.Label(row, text="0", width=4)
            value_label.pack(side="right")
            var = tk.DoubleVar(master=self, value=getattr(coyote, f"intensity_{channel.lower()}"))
            scale = ttk.Scale(
                row,
                from_=0,
                to=200,
                orient="horizontal",
                variable=var,
                command=lambda value, ch=channel: self._set_intensity(ch, value),
            )
            scale.pack(side="left", fill="x", expand=True, padx=6)
            bind_wheel(scale, lambda delta, ch=channel: self._nudge_intensity(ch, delta))
            bind_wheel(row, lambda delta, ch=channel: self._nudge_intensity(ch, delta))
            scope = PulseScope(parent, width=120, height=46)
            scope.pack(fill="x", pady=(4, 0))
            self._paw_blocks.setdefault("_coyote", {})
            self._paw_blocks["_coyote"][channel] = {
                "var": var,
                "label": value_label,
                "scope": scope,
                "scale": scale,
            }

    def _build_pawprint(self, key: str) -> None:
        device = self.engine.get_pawprint(key)
        if device is None:
            return
        frame = ttk.LabelFrame(self.body, text=f"{key} (virtual)", padding=8)
        frame.pack(fill="x", pady=(0, 8))

        top = ttk.Frame(frame)
        top.pack(fill="x")

        pressed = tk.BooleanVar(master=self, value=device.button_pressed)
        button = tk.Button(
            top,
            text="Button: pressed" if device.button_pressed else "Button: released",
            relief="flat",
            bg=DARK["button"],
            fg=DARK["fg"],
            activebackground=DARK["button_active"],
            activeforeground=DARK["fg"],
            command=lambda k=key: self._toggle_button(k),
        )
        button.pack(side="left")

        swatch = ColorButton(top, color=device.color, command=lambda color, k=key: self._set_color(k, color))
        swatch.pack(side="left", padx=(10, 0))
        ttk.Label(top, text="indicator color", foreground=DARK["muted"]).pack(side="left", padx=(6, 0))

        middle = ttk.Frame(frame)
        middle.pack(fill="x", pady=(6, 0))

        gizmo = tk.Canvas(
            middle,
            width=110,
            height=110,
            bg=DARK["panel"],
            highlightthickness=1,
            highlightbackground=DARK["border"],
            cursor="crosshair",
        )
        gizmo.pack(side="left")
        gizmo.bind("<ButtonPress-1>", lambda event, k=key: self._gizmo(k, event))
        gizmo.bind("<B1-Motion>", lambda event, k=key: self._gizmo(k, event))

        right = ttk.Frame(middle)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        angle_z = self._slider_row(right, "angle Z", -128, 127, device.angle_z,
                                   lambda value, k=key: self._set_angle(k, "z", value))
        accel = self._slider_row(right, "acceleration", 0, 255, device.acceleration,
                                 lambda value, k=key: self._set_acceleration(k, value))
        info = tk.StringVar(value="")
        ttk.Label(right, textvariable=info, foreground=DARK["muted"]).pack(anchor="w", pady=(4, 0))

        self._paw_blocks[key] = {
            "device": device,
            "frame": frame,
            "button": button,
            "pressed": pressed,
            "swatch": swatch,
            "gizmo": gizmo,
            "angle_z": angle_z,
            "accel": accel,
            "info": info,
        }
        self._draw_gizmo(key)

    def _slider_row(self, parent, caption: str, minimum: int, maximum: int, value: float, command):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=1)
        ttk.Label(row, text=caption, width=10).pack(side="left")
        label = ttk.Label(row, text=str(int(value)), width=5)
        label.pack(side="right")
        var = tk.DoubleVar(master=self, value=value)

        def apply(raw) -> None:
            current = max(minimum, min(maximum, int(round(float(raw)))))
            label.configure(text=str(current))
            command(current)

        scale = ttk.Scale(
            row,
            from_=minimum,
            to=maximum,
            orient="horizontal",
            variable=var,
            command=apply,
        )
        scale.pack(side="left", fill="x", expand=True, padx=(4, 6))

        def wheel(delta: float) -> None:
            var.set(max(minimum, min(maximum, var.get() + delta)))
            apply(var.get())

        bind_wheel(scale, wheel)
        bind_wheel(row, wheel)
        return {"var": var, "label": label, "scale": scale}

    def _nudge_intensity(self, channel: str, delta: float) -> None:
        coyote = self.engine.coyote
        if coyote is None:
            return
        current = getattr(coyote, f"intensity_{channel.lower()}")
        self._set_intensity(channel, max(0, min(200, current + delta)))

    # ---------------------------------------------------------------- команды
    def _set_intensity(self, channel: str, value) -> None:
        coyote = self.engine.coyote
        if coyote is None:
            return
        coyote.set_strength(channel, int(float(value)))
        self.engine.notify_state()

    def _toggle_button(self, key: str) -> None:
        device = self.engine.get_pawprint(key)
        if device is None:
            return
        device.button_pressed = not device.button_pressed
        block = self._paw_blocks.get(key)
        if block is not None:
            block["button"].configure(
                text="Button: pressed" if device.button_pressed else "Button: released"
            )

    def _set_color(self, key: str, color: int) -> None:
        device = self.engine.get_pawprint(key)
        if device is not None:
            device.color = int(color)

    def _set_acceleration(self, key: str, value: int) -> None:
        device = self.engine.get_pawprint(key)
        if device is not None:
            device.acceleration = max(0, min(255, int(value)))
        block = self._paw_blocks.get(key)
        if block is not None:
            block["accel"]["var"].set(max(0, min(255, int(value))))
            block["accel"]["label"].configure(text=str(int(value)))

    def _set_angle(self, key: str, axis: str, value: int) -> None:
        device = self.engine.get_pawprint(key)
        if device is None:
            return
        value = max(-128, min(127, int(value)))
        setattr(device, f"angle_{axis}", value)
        block = self._paw_blocks.get(key)
        if block is not None and axis == "z":
            block["angle_z"]["var"].set(value)
            block["angle_z"]["label"].configure(text=str(value))
        self._draw_gizmo(key)

    def _gizmo(self, key: str, event) -> None:
        device = self.engine.get_pawprint(key)
        block = self._paw_blocks.get(key)
        if device is None or block is None:
            return
        size = 110
        rx = max(0.0, min(1.0, event.x / size))
        ry = max(0.0, min(1.0, event.y / size))
        device.angle_x = int(round((rx * 2 - 1) * 127))
        device.angle_y = int(round((ry * 2 - 1) * 127))
        self._draw_gizmo(key)

    def _draw_gizmo(self, key: str) -> None:
        if self._closed:
            return
        block = self._paw_blocks.get(key)
        device = self.engine.get_pawprint(key)
        if block is None or device is None:
            return
        canvas = block["gizmo"]
        try:
            canvas.delete("all")
            size = 110
            center = size / 2
            canvas.create_line(center, 0, center, size, fill=DARK["border"])
            canvas.create_line(0, center, size, center, fill=DARK["border"])
            x = (device.angle_x / 127 + 1) / 2 * size
            y = (device.angle_y / 127 + 1) / 2 * size
            canvas.create_oval(x - 4, y - 4, x + 4, y + 4, outline=DARK["fg"], width=1)
        except tk.TclError:
            # The canvas is already gone (window destroyed mid-update).
            return

    # ------------------------------------------------------------------ опрос
    def _schedule_poll(self) -> None:
        if self._closed:
            return
        self._poll_job = self.after(self.POLL_MS, self._poll)

    def _poll(self) -> None:
        """Refresh the controls; close the window if the simulator stopped."""
        self._poll_job = None
        if self._closed or not self.winfo_exists():
            return
        if not self.engine.simulator_active or self.engine.coyote is None:
            # Stopped elsewhere (engine.stop, disable_simulator, devices gone):
            # do not keep showing stale controls. close() runs the same path as
            # the title-bar close and the toggle button.
            self.close()
            return
        try:
            self._refresh()
        except tk.TclError:
            self.close()
            return
        self._schedule_poll()

    def _refresh(self) -> None:
        """Copy device state into the widgets; every device may be gone."""
        coyote = self.engine.coyote
        blocks = self._paw_blocks.get("_coyote")
        if coyote is not None and isinstance(blocks, dict):
            streaming = "streaming" if coyote.streaming else "silent"
            self.coyote_info.set(
                f"battery {coyote.battery}% · {streaming} · frames {coyote.pulse_seq}"
            )
            for channel in ("A", "B"):
                block = blocks.get(channel)
                if block is None:
                    continue
                value = getattr(coyote, f"intensity_{channel.lower()}")
                block["label"].configure(text=str(value))
                block["var"].set(value)
                if coyote.pulse_seq != self._scope_seq:
                    block["scope"].clear()
                    if channel == "A":
                        block["scope"].push(coyote.last_pulse_a)
                    else:
                        block["scope"].push(coyote.last_pulse_b)
            if coyote.pulse_seq != self._scope_seq:
                self._scope_seq = coyote.pulse_seq

        for key, block in list(self._paw_blocks.items()):
            if key == "_coyote":
                continue
            device = self.engine.get_pawprint(key)
            if device is None:
                continue
            frame = device.raw_frame
            if frame is not None:
                block["info"].set(
                    f"seq {frame.sequence} · accel {frame.acceleration} · "
                    f"x {frame.angle_x} y {frame.angle_y} z {frame.angle_z}"
                )
            # Синхронизируем ползунки, если состояние поменяли извне.
            block["accel"]["var"].set(device.acceleration)
            block["angle_z"]["var"].set(device.angle_z)
            block["accel"]["label"].configure(text=str(device.acceleration))
            block["angle_z"]["label"].configure(text=str(device.angle_z))

    # ------------------------------------------------------------------ жизнь
    def close(self) -> None:
        """Close the window, stopping the simulator and the module session.

        This is the path of the title bar, the toggle button and an externally
        stopped simulator noticed by ``_poll``. It is idempotent and never
        raises, so destroy callbacks cannot loop back into it.
        """
        if self._closed:
            return
        self._closed = True
        self._cancel_poll()
        self._stop_session()
        try:
            super().destroy()
        except tk.TclError:
            pass

    @property
    def closed(self) -> bool:
        """True once the window decided to stop and destroy itself."""
        return self._closed

    def _stop_session(self) -> None:
        """Stop the user module first (devices still exist for its shutdown)."""
        stop = getattr(self.engine, "stop_user_module", None)
        if callable(stop):
            try:
                stop()
            except Exception:  # noqa: BLE001 - closing must never raise
                pass
        try:
            self.engine.disable_simulator()
        except Exception:  # noqa: BLE001
            pass

    def _cancel_poll(self) -> None:
        job, self._poll_job = self._poll_job, None
        if job is None:
            return
        try:
            self.after_cancel(job)
        except tk.TclError:
            pass

    def destroy(self) -> None:
        """Tk destroy: a direct destroy also ends the live simulation."""
        if not self._closed:
            self.close()
            return
        self._cancel_poll()
        try:
            super().destroy()
        except tk.TclError:
            pass
