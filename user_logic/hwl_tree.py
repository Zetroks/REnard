"""Showcase: browse the HWL library as a collapsible tree and play it in stereo.

The window has a transport row, labels and a ``file_tree`` widget fed by
``app.hwl_tree()``. Clicking a file selects it and starts playback immediately;
every 100 ms ``tick`` appends the left side of the file to channel A and the
right side to channel B, so an HWL file becomes a real stereo wave. Play
restarts the selected file from the beginning, Stop clears both live queues.

All file access stays in the engine: the module runs in the sandbox and only
sees the nested tree dictionaries that ``app.hwl_tree()`` returns.
"""

from engine import Module


class HwlTree(Module):
    AHEAD = 3  # frames kept in the live queue on channel A
    UI_MS = 100.0  # progress bar and clock refresh period
    CHANNEL = "A"  # left side
    CHANNEL_B = "B"  # right side
    FRAME_PULSES = 4  # one B0 frame = four 25 ms pulses

    def __init__(self):
        self.app = None
        self.window = None
        self.tree = None
        self.file_tree = None
        self.progress = None
        self.current = None
        self.filename = None
        self.status = None
        self.data = None
        self.selected = None
        self.index = 0
        self.total_frames = 0
        self.playing = False
        self.amp_scale = 1.0
        self._ui_accum = 0.0

    # ---------------------------------------------------------------- lifecycle
    def init(self, app):
        self.app = app
        self.window = app.window("HWL tree", (760, 620))
        self.window.layout("column")

        # Compact two-row header: transport+clock, then the muted file line.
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

        self.tree = self.window.file_tree(
            app.hwl_tree(), on_file=self._select_and_play
        )
        # The tree is the expanding row and takes every spare pixel.
        self.window.add_row(self.tree, weight=1)
        # Alias for modules/tests that prefer the widget name over "tree".
        self.file_tree = self.tree
        app.log("hwl_tree ready")

    def shutdown(self, app):
        self.playing = False
        app.clear_waveform(self.CHANNEL)
        app.clear_waveform(self.CHANNEL_B)
        app.log("hwl_tree stopped")

    # -------------------------------------------------------------------- files
    def _select_and_play(self, path):
        """File-tree callback: select the file and start it right away."""
        if not self._select(path):
            return
        self._start()

    def _select(self, path):
        """Make one file active, stop playback and load its stereo pulses."""
        self.playing = False
        self.index = 0
        self.app.clear_waveform(self.CHANNEL)
        self.app.clear_waveform(self.CHANNEL_B)
        self.selected = path
        self.filename.configure(text=self._display_name(path))
        data = self.app.load_hwl(path)
        if data is None or data.frame_count <= 0:
            self.data = None
            self.total_frames = 0
            self.progress.configure(value=0)
            self._refresh_ui()
            self._set_status("cannot load the file")
            return False
        self.data = data
        self.total_frames = self.data.frame_count
        self.progress.configure(value=0)
        self._refresh_ui()
        self._set_status(
            f"{self.data.pulse_count} pulses, {self._mmss(self.data.duration_s)}"
        )
        return True

    def _start(self):
        """Restart the selected file from frame 0 on both channels."""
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

    # ------------------------------------------------------------------ buttons
    def _on_play(self):
        self._start()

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
        """Jump to ``fraction`` (0..1) and keep playing/paused as it was.

        The old frames are dropped from both channels, so a running file
        continues from the new position on the very next tick.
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
            # Both sides are queued: wait for the B0 loop to drain them.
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
            # Pacing uses channel A; the right side follows every left frame.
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
        played = min(
            total, min(self.index, self.total_frames) * self.FRAME_PULSES / rate
        )
        self.current.configure(
            text=f"current: {self._mmss(played)} / {self._mmss(total)}"
        )
        percent = min(100.0, self.index * 100.0 / self.total_frames)
        self.progress.configure(value=percent)

    def _set_status(self, text: str):
        if self.status is not None and self.status.cget("text") != text:
            self.status.configure(text=text)

    @staticmethod
    def _display_name(path) -> str:
        return str(path).replace("\\", "/").rsplit("/", 1)[-1]

    @staticmethod
    def _mmss(seconds: float) -> str:
        total = max(0, int(seconds))
        return f"{total // 60}:{total % 60:02d}"
