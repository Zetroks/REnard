"""Демо волн: ambient Breathing играет в цикле, нажатие кнопки — Temp Tide один раз."""

from engine import Module


class WaveDemo(Module):
    def init(self, app):
        app.play_ambient("waves/breathing.json", "A")
        app.log("ambient: Breathing (в цикле)")

    def on_button(self, app, key: str, pressed: bool):
        if pressed:
            app.play_temp("waves/tide.json", "A")
            app.log("temp: Tide (один раз)")

    def shutdown(self, app):
        app.stop_pulses()
        app.log("волны остановлены")
