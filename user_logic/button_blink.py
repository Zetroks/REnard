"""Тестовая сессия: одна кнопка PawPrint.

Пока кнопка нажата — плечевые огни мигают между выбранным цветом и выключенным.
Отпустили — свет гаснет. Каждое новое нажатие берёт следующий цвет по кругу,
чтобы было видно, что состояние модуля живёт между нажатиями.
"""

from engine import LedColor, Module


class ButtonBlink(Module):
    COLORS = (
        LedColor.YELLOW,
        LedColor.RED,
        LedColor.PURPLE,
        LedColor.BLUE,
        LedColor.CYAN,
        LedColor.GREEN,
        LedColor.WHITE,
    )

    def init(self, app):
        self.index = 0
        self.bright = None  # устройство, которое сейчас мигает
        app.log("button_blink готов: нажимайте кнопку на PawPrint")

    def on_button(self, app, key: str, pressed: bool):
        device = app.pawprint(key)
        if device is None:
            return

        if pressed:
            color = self.COLORS[self.index % len(self.COLORS)]
            self.index += 1
            device.set_led_blink(color, LedColor.OFF, 1)
            self.bright = key
            app.log(f"{key}: нажато, мигаю {color.name.lower()}")
        else:
            device.set_led(LedColor.OFF)
            self.bright = None
            app.log(f"{key}: отпущено")

    def shutdown(self, app):
        for key in app.pawprints():
            device = app.pawprint(key)
            if device is not None:
                device.set_led(LedColor.OFF)
        app.log("button_blink остановлен")
