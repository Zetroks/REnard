"""Демо живой волны: кадры считаются математикой в tick и уходят в очередь.

Каждый кадр — окно 100 мс: 4 частоты (по одной на 25 мс) и 4 интенсивности.
Частота гуляет синусом, интенсивность — своим синусом с другой скоростью.
"""

import math

from engine import Module


class SineDemo(Module):
    def init(self, app):
        self.app = app
        self.time = 0.0
        self.accum = 0.0
        app.log("sine_demo: живая очередь запущена")

    def tick(self, app, dt_ms: float):
        self.time += dt_ms / 1000.0
        self.accum += dt_ms
        # Кадр = 100 мс, поэтому генерируем не чаще 10 раз в секунду.
        if self.accum < 100:
            return
        self.accum -= 100
        if app.pending_frames("A") > 3:  # не копим задержку
            return

        base = 10 + 20 * (0.5 + 0.5 * math.sin(self.time * 0.7))   # период 10…30 мс
        amp = 45 + 40 * (0.5 + 0.5 * math.sin(self.time * 1.9))    # 45…85
        freqs = [int(base + 4 * math.sin(self.time * 11 + i)) for i in range(4)]
        ints = [int(amp)] * 4
        app.append_waveform(freqs, ints, "A")

    def shutdown(self, app):
        app.clear_waveform("A")
        app.log("sine_demo остановлен")
