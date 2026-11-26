"""Showcase: calibrate PawPrint positions with toggle buttons and watch the distance.

Click "Calibrate pos 1" while every included PawPrint sits at position 1, then
click "Stop pos 1"; repeat for position 2. The widget records the angle box per
device and shows a live signed distance: negative inside the box, positive outside.
"""

from engine import Module


class CalibratorDemo(Module):
    TITLE = "Calibrator"
    SIZE = (520, 420)
    INSTRUCTION = (
        "Click Calibrate pos 1 while you move every included PawPrint to "
        "position 1, then click Stop pos 1; do the same for pos 2."
    )

    def init(self, app):
        self.app = app
        self.window = app.window(self.TITLE, self.SIZE)
        self.window.layout("column")

        self.instruction = self.window.label(self.INSTRUCTION)
        self.instruction.configure(wraplength=480, justify="left")
        self.calibrator = self.window.paw_calibrator()
        self.status = self.window.label("pos 1 distance: –    pos 2 distance: –")

        app.every(200, self._refresh_status)
        app.log("calibrator_demo ready")

    def _refresh_status(self):
        values = self.calibrator.distances()
        self.status.configure(
            text=(
                f"pos 1 distance: {self._format(values['pos1'])}    "
                f"pos 2 distance: {self._format(values['pos2'])}"
            )
        )

    @staticmethod
    def _format(value):
        return "–" if value is None else f"{value:.1f}"

    def tick(self, app, dt_ms: float):
        pass

    def shutdown(self, app):
        app.log("calibrator_demo stopped")
