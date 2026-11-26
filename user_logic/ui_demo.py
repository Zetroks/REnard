"""Демо окна модуля: группа, тачпад, поле, слайдер, бар, выбор PawPrint и таймер."""

from engine import LedColor, Module


class UiDemo(Module):
    def init(self, app):
        self.app = app
        self.window = app.window("UI demo", (460, 520))
        self.window.layout("grid")

        controls = self.window.group("Управление")
        self.power = controls.field(
            "Сила", value=10, minimum=0, maximum=100, on_change=self._on_power
        )
        self.smooth = controls.slider(
            "Плавно", value=20, minimum=0, maximum=100, on_change=self._on_slider
        )
        self.blink = controls.button("Мигнуть", on_click=self._on_blink)

        self.pad = self.window.touchpad("Проведи по площадке", on_touch=self._on_touch)
        self.target = self.window.paw_selector("Устройство", on_change=self._on_target)
        self.level = self.window.bar("Уровень", value=0, maximum=100)
        self.status = self.window.label("готов")

        self.intensity = 0
        self.speed = 1
        app.log("ui_demo готов")

    def _on_touch(self, x: float, y: float):
        value = int(round((1.0 - y) * 100))
        self._set_intensity(value)
        self.status.configure(text=f"x={x:.2f} y={y:.2f} -> {value}")

    def _on_power(self, value: int):
        self._set_intensity(value)
        self.status.configure(text=f"сила {value}")

    def _on_slider(self, value: int):
        self._set_intensity(value)
        self.status.configure(text=f"плавно {value}")

    def _on_target(self, key):
        self.status.configure(text=f"цель {key}")

    def _on_blink(self):
        target = self.target.get()
        keys = [target] if target else self.app.pawprints()
        for key in keys:
            device = self.app.pawprint(key)
            if device is not None:
                device.set_led_blink(LedColor.GREEN, LedColor.OFF, self.speed)
        self.status.configure(text="мигнул")

    def _set_intensity(self, value: int):
        self.intensity = max(0, min(100, value))
        self.level.set(self.intensity)
        if self.app.coyote is not None:
            self.app.coyote.set_strength("A", self.intensity)

    def shutdown(self, app):
        app.log("ui_demo остановлен")
