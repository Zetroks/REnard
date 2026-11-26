"""Showcase на numpy: кадры собираются как `frame += frame.sin(freq) * ampl + noise`.

Очередь держится на 3 кадра вперёд, поэтому ползунки отзываются почти сразу,
а форма сигнала переключается на лету: sin / square / saw / triangle.
"""

import math

import numpy as np

from engine import Frame, Module


class NumpyLab(Module):
    AHEAD = 3
    SHAPES = ("sin", "square", "saw", "triangle")

    def __init__(self):
        self.app = None
        self.window = None
        self.preview = None
        self.status = None
        self.next_time = 0.0
        self.built = 0
        self.last: Frame | None = None

    def init(self, app):
        self.app = app
        self.window = app.window("Numpy lab", (600, 380))
        self.window.layout("row")

        freq = self.window.group("Частота (период, мс)")
        self.base_freq = freq.slider("base freq", value=60, minimum=1, maximum=240, step=1)
        self.freq_shape = freq.pill("форма", options=self.SHAPES, value="sin")
        self.freq_hz = freq.slider(
            "lfo, Гц", value=1.0, minimum=0.1, maximum=10.0, step=0.1, decimals=1
        )
        self.freq_amp = freq.slider("lfo ampl", value=25, minimum=0, maximum=120, step=1)
        self.freq_noise = freq.slider("noise", value=3, minimum=0, maximum=60, step=1)

        amp = self.window.group("Амплитуда (0…100)")
        self.base_amp = amp.slider("base amp", value=55, minimum=0, maximum=100, step=1)
        self.amp_shape = amp.pill("форма", options=self.SHAPES, value="sin")
        self.amp_hz = amp.slider(
            "lfo, Гц", value=1.5, minimum=0.1, maximum=10.0, step=0.1, decimals=1
        )
        self.amp_amp = amp.slider("lfo ampl", value=30, minimum=0, maximum=100, step=1)
        self.amp_noise = amp.slider("noise", value=4, minimum=0, maximum=50, step=1)
        self.status = amp.label("прогрев")

        preview = self.window.group("Последний кадр", layout="column")
        self.preview = preview.canvas(height=70)

        app.every(150, self._refresh)
        app.log("numpy_lab готов")

    # ------------------------------------------------------------------ кадры
    def build(self, moment: float) -> Frame:
        """Кадр на момент времени: математика в одну строку на канал."""
        frame = Frame(moment, freq=self.base_freq.get(), amp=self.base_amp.get())

        shapes = {
            "sin": frame.sin,
            "square": frame.square,
            "saw": frame.saw,
            "triangle": frame.triangle,
        }
        freq_wave = shapes[self.freq_shape.get()](
            self.freq_hz.get(), amp=self.freq_amp.get()
        )
        frame.add_freq(freq_wave + frame.noise(self.freq_noise.get()))

        amp_wave = shapes[self.amp_shape.get()](
            self.amp_hz.get(), phase=1.0, amp=self.amp_amp.get()
        )
        frame += amp_wave + frame.noise(self.amp_noise.get())

        # Та же пара строк, но на numpy: мягкое ограничение без «полок».
        frame.freq = np.clip(frame.freq, 1, 255)
        frame.amp = np.clip(frame.amp, 0, 100)
        return frame

    def tick(self, app, dt_ms: float):
        if app.coyote is None:
            return
        for _ in range(self.AHEAD):
            if app.pending_frames("A") >= self.AHEAD:
                break
            frame = self.build(self.next_time)
            if not frame.send(app, "A"):
                break
            self.last = frame
            self.next_time += 0.1
            self.built += 1

    # ---------------------------------------------------------------- сервис
    def _refresh(self):
        try:
            if not self.window.winfo_exists():
                return
            if self.app is None or self.app.coyote is None:
                self.status.configure(text="нет Coyote — кадры не выводятся")
                return
            self.status.configure(
                text=f"кадров {self.built} · в очереди {self.app.pending_frames('A')}"
            )
            if self.last is not None and self.preview is not None:
                self._draw_preview()
        except Exception:  # noqa: BLE001
            pass

    def _draw_preview(self) -> None:
        """Четыре слота кадра: высота — амплитуда, цвет — частота."""
        canvas = self.preview
        canvas.delete("all")
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1:
            width = 200
        if height <= 1:
            height = 70
        slot = width / 4.0
        for index, (freq, level) in enumerate(zip(self.last.freqs, self.last.ints)):
            bar_height = max(1.0, (level / 100.0) * (height - 2))
            canvas.create_rectangle(
                index * slot + 1,
                height - bar_height,
                (index + 1) * slot - 1,
                height,
                fill=self.app.frequency_color(freq),
                outline="",
            )

    def shutdown(self, app):
        app.clear_waveform("A")
        app.log("numpy_lab остановлен")
