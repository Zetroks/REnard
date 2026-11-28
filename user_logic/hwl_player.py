"""Showcase: play stereo HWL pulse files ("YEAHBOI!") frame by frame.

The board lists every HWL file found by ``app.hwl_files()`` (the bundled
``HWL (v2 Yin)`` library, or the project root when it is absent). Selecting a
file loads it through ``app.load_hwl()``; Play resets the frame index and lets
``tick`` feed the live queues, so the module keeps the pace and the progress bar
stays honest. HWL is stereo, so every frame is sent twice: the left side to
channel A and the right side to channel B. The heavy loading and scanning stays
in the engine: module code runs in the sandbox and has no filesystem access of
its own.
"""

from engine import Module


class HwlPlayer(Module):
    AHEAD = 3  # frames kept in the live queue, like wave_lab
    MAX_BUTTONS = 400  # enough for the library, still responsive in tkinter
    UI_MS = 100.0  # progress bar and clock refresh period
    CHANNEL = "A"  # left side
    CHANNEL_B = "B"  # right side
    FRAME_PULSES = 4  # one B0 frame = four 25 ms pulses

    def __init__(self):
        self.app = None
        self.window = None
        self.board = None
        self.progress = None
        self.current = None
        self.filename = None
        self.status = None
        self.files = []
        self.data = None
        self.selected = None
        self.index = 0
        self.total_frames = 0
        self.playing = False
        self.amp_scale = 1.0
        self._buttons = {}
        self._ui_accum = 0.0

    # ---------------------------------------------------------------- lifecycle
    def init(self, app):
        self.app = app
        self.window = app.window("HWL player", (720, 560))
        self.window.layout("column")

        # One compact transport line and one muted file line; the board below
        # takes all remaining height.
        header = self.window.group("", layout="column", compact=True)
        controls = header.group("", layout="row", compact=True)
        controls.button("Play", on_click=self._on_play, width=4, compact=True)
        controls.button("Stop", on_click=self._on_stop, width=4, compact=True)
        self.progress = controls.progress(
            length=220, maximum=100, on_seek=self._seek
        )
        self.current = controls.label(
            "current: 0:00 / 0:00", font=("Segoe UI", 9)
        )
        self.status = controls.label("ready", font=("Segoe UI", 9), muted=True)
        self.filename = header.label(
            "no file selected", font=("Segoe UI", 9), muted=True
        )
        self.window.add_row(header, weight=0)

        self.board = self.window.scroll(height=360)
        self.window.add_row(self.board, weight=1)
        self._load_files()
        app.log("hwl_player ready")

    def shutdown(self, app):
        self.playing = False
        app.clear_waveform(self.CHANNEL)
        app.clear_waveform(self.CHANNEL_B)
        app.log("hwl_player stopped")

    # -------------------------------------------------------------------- files
    def _load_files(self):
        self.files = list(self.app.hwl_files())
        shown = self.files[: self.MAX_BUTTONS]
        self._buttons = {}
        for path in shown:
            button = self.board.button(
                path.name, on_click=lambda p=path: self._select(p)
            )
            self._buttons[path] = button
        if len(self.files) > self.MAX_BUTTONS:
            self.board.label(
                f"showing the first {self.MAX_BUTTONS} of {len(self.files)} files"
            )
        if not shown:
            self.board.label("no .hwl files found")
            self._set_status("no .hwl files found")
            return
        self._select(shown[0])

    def _select(self, path):
        """Make one file active, stop the current playback and load its pulses."""
        self.playing = False
        self.index = 0
        self.app.clear_waveform(self.CHANNEL)
        self.app.clear_waveform(self.CHANNEL_B)
        self.selected = path
        self.filename.configure(text=path.name)
        data = self.app.load_hwl(path)
        if data is None or data.frame_count <= 0:
            self.data = None
            self.total_frames = 0
            self.progress.configure(value=0)
            self._set_status("cannot load the file")
            self._refresh_ui()
            self._highlight()
            return
        self.data = data
        self.total_frames = self.data.frame_count
        self.progress.configure(value=0)
        self._highlight()
        self._refresh_ui()
        self._set_status(
            f"{self.data.pulse_count} pulses, {self._mmss(self.data.duration_s)}"
        )

    def _highlight(self):
        """Mark the active board button; the marker keeps it visible in ttk."""
        for path, button in self._buttons.items():
            marker = "● " if path == self.selected else "○ "
            button.button.configure(text=marker + path.name)

    # ------------------------------------------------------------------ buttons
    def _on_play(self):
        if self.data is None or self.total_frames <= 0:
            self._set_status("no file selected")
            return
        self.app.clear_waveform(self.CHANNEL)
        self.app.clear_waveform(self.CHANNEL_B)
        self.index = 0
        self.playing = True
        self._ui_accum = 0.0
        self.progress.configure(value=0)
        self._refresh_ui()
        if self.app.coyote is None:
            self._set_status("not connected")
        else:
            self._set_status("playing")

    def _on_stop(self):
        self.playing = False
        self.index = 0
        self.app.clear_waveform(self.CHANNEL)
        self.app.clear_waveform(self.CHANNEL_B)
        self.progress.configure(value=0)
        self._refresh_ui()
        self._set_status("stopped")

    # ------------------------------------------------------------------- seek
    def _seek(self, fraction):
        """Jump to ``fraction`` (0..1) of the file and keep the current mode.

        Both live queues are cleared first, so playback (when it was running)
        resumes from the new frame immediately instead of draining old frames.
        """
        if self.data is None or self.total_frames <= 0:
            self.progress.configure(value=0)
            return
        fraction = max(0.0, min(1.0, float(fraction)))
        self.index = min(
            self.total_frames, max(0, int(fraction * self.total_frames))
        )
        self.app.clear_waveform(self.CHANNEL)
        self.app.clear_waveform(self.CHANNEL_B)
        self._ui_accum = 0.0
        self._refresh_ui()
        if self.playing:
            if self.app.coyote is None:
                self._set_status("not connected")
            else:
                self._set_status("playing")
        else:
            self._set_status("paused")

    # -------------------------------------------------------------------- tick
    def tick(self, app, dt_ms: float):
        self._ui_accum += dt_ms
        if self._ui_accum >= self.UI_MS:
            self._ui_accum = 0.0
            self._refresh_ui()

        if not self.playing or self.data is None:
            return
        if app.coyote is None:
            self._set_status("not connected")
            return
        if self.index >= self.total_frames:
            # Everything is queued: wait for the B0 loop to drain it, then finish.
            if (
                app.pending_frames(self.CHANNEL) == 0
                and app.pending_frames(self.CHANNEL_B) == 0
            ):
                self._finish()
            return
        for _ in range(self.AHEAD):
            if app.pending_frames(self.CHANNEL) >= self.AHEAD:
                break
            left = app.hwl_frame(
                self.data, self.index, side="left", amp_scale=self.amp_scale
            )
            right = app.hwl_frame(
                self.data, self.index, side="right", amp_scale=self.amp_scale
            )
            if left is None or right is None:
                self._finish()
                return
            freqs, ints = left
            if not app.append_waveform(freqs, ints, self.CHANNEL):
                self._set_status("not connected")
                return
            # The right side is appended together with the left one: pacing is
            # based on channel A only, so both queues stay in step.
            rfreqs, rints = right
            app.append_waveform(rfreqs, rints, self.CHANNEL_B)
            self.index += 1
            if self.index >= self.total_frames:
                break

    def _finish(self):
        self.playing = False
        self.index = self.total_frames
        self.app.clear_waveform(self.CHANNEL)
        self.app.clear_waveform(self.CHANNEL_B)
        self.progress.configure(value=100)
        self._refresh_ui()
        self._set_status("finished")

    # ------------------------------------------------------------------ display
    def _refresh_ui(self):
        if self.data is None or self.total_frames <= 0:
            self.current.configure(text="current: 0:00 / 0:00")
            return
        total = max(0.0, float(self.data.duration_s))
        rate = float(self.data.pulse_rate)
        played = min(total, min(self.index, self.total_frames) * self.FRAME_PULSES / rate)
        self.current.configure(
            text=f"current: {self._mmss(played)} / {self._mmss(total)}"
        )
        percent = min(100.0, self.index * 100.0 / self.total_frames)
        self.progress.configure(value=percent)

    def _set_status(self, text: str):
        if self.status is not None and self.status.cget("text") != text:
            self.status.configure(text=text)

    @staticmethod
    def _mmss(seconds: float) -> str:
        total = max(0, int(seconds))
        return f"{total // 60}:{total % 60:02d}"
