"""Шаблон модуля: скопируйте файл в свой и меняйте под задачу."""

from engine import Module


class Example(Module):
    def init(self, app):
        self.time = 0.0
        self.window = app.window("Example", (320, 260))
        self.window.layout("column")
        self.power = self.window.field("Сила", value=0, minimum=0, maximum=100)
        self.status = self.window.label("готов")
        app.log("example: запущен")

    def tick(self, app, dt_ms):
        self.time += dt_ms / 1000.0
        self.status.configure(text=f"работаю {self.time:5.1f} с")

    def on_button(self, app, key, pressed):
        if pressed and app.coyote is not None:
            app.coyote.set_strength("A", self.power.get())

    def shutdown(self, app):
        app.log("example: остановлен")
