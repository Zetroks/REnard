"""Showcase: живая волна из синусов и шума, с окном настроек.

Очередь подкачивается ровно на 2–3 кадра вперёд: волна реагирует на ползунки сразу,
но и не отстаёт. Каждый кадр — 4 слота по 25 мс, поэтому синус успевает «проехать»
внутри одного окна.
"""

import math
import random

from engine import Module


class Stub:
    """Заглушка для тестов: подменяет ползунок."""

    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value


class WaveLab(Module):
    AHEAD = 3  # сколько кадров держим в очереди

    def __init__(self):
        self.app = None
        self.window = None
        self.next_time = 0.0
        self.built = 0

    def init(self, app):
        self.app = app
        self.next_time = 0.0
        self.built = 0
        self.window = app.window("Wave lab", (560, 420))
        self.window.layout("row")  # две группы рядом

        freq = self.window.group("Частота (период, мс)")
        self.base_freq = freq.slider("base freq", value=50, minimum=1, maximum=240, step=1)
        self.freq_sine_hz = freq.slider(
            "size freq, Гц", value=1.0, minimum=0.1, maximum=10.0, step=0.1, decimals=1
        )
        self.freq_sine_amp = freq.slider("sine ampl", value=20, minimum=0, maximum=120, step=1)
        self.freq_noise = freq.slider("noise", value=4, minimum=0, maximum=60, step=1)

        amp = self.window.group("Амплитуда импульса (0…100)")
        self.base_amp = amp.slider("base amp", value=60, minimum=0, maximum=100, step=1)
        self.amp_sine_hz = amp.slider(
            "size freq, Гц", value=1.5, minimum=0.1, maximum=10.0, step=0.1, decimals=1
        )
        self.amp_sine_amp = amp.slider("sine ampl", value=25, minimum=0, maximum=100, step=1)
        self.amp_noise = amp.slider("noise", value=3, minimum=0, maximum=50, step=1)

        self.status = amp.label("прогрев")
        app.every(500, self._refresh_status)
        app.log("wave_lab готов")

    # ------------------------------------------------------------------ тик
    def tick(self, app, dt_ms: float):
        if app.coyote is None:
            return  # без стимулятора кадры некуда складывать
        # Ограниченный цикл: даже если очередь «не принимает» кадры, тик завершится.
        for _ in range(self.AHEAD):
            if app.pending_frames("A") >= self.AHEAD:
                break
            freqs, ints = self._frame(self.next_time)
            if not app.append_waveform(freqs, ints, "A"):
                break
            self.next_time += 0.1  # кадр = 100 мс
            self.built += 1

    # ------------------------------------------------------------- генерация
    def _frame(self, moment: float):
        """Кадр: 4 слота по 25 мс; у каждого своё время внутри окна."""
        base_freq = self.base_freq.get()
        sine_hz = self.freq_sine_hz.get()
        sine_amp = self.freq_sine_amp.get()
        noise = self.freq_noise.get()

        base_amp = self.base_amp.get()
        amp_hz = self.amp_sine_hz.get()
        amp_sine = self.amp_sine_amp.get()
        amp_noise = self.amp_noise.get()

        freqs, ints = [], []
        for index in range(4):
            slot = moment + index * 0.025
            value = base_freq + sine_amp * math.sin(2 * math.pi * sine_hz * slot)
            value += random.uniform(-noise, noise) if noise else 0.0
            freqs.append(int(max(1, min(255, round(value)))))

            level = base_amp + amp_sine * math.sin(2 * math.pi * amp_hz * slot + 1.0)
            level += random.uniform(-amp_noise, amp_noise) if amp_noise else 0.0
            ints.append(int(max(0, min(100, round(level)))))
        return freqs, ints

    # --------------------------------------------------------------- сервис
    def _refresh_status(self):
        try:
            if not self.window.winfo_exists():
                return
            if self.app.coyote is None:
                self.status.configure(text="нет Coyote — кадры не выводятся")
                return
            self.status.configure(
                text=f"кадров собрано {self.built}, в очереди {self.app.pending_frames('A')}"
            )
        except Exception:  # noqa: BLE001
            pass

    def shutdown(self, app):
        app.clear_waveform("A")
        app.log("wave_lab остановлен")
