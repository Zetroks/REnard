"""Showcase: calibrate PawPrint positions as 3D convex hulls of their angles.

Click "Calibrate pos 1" while every included PawPrint sweeps through position 1,
then click "Stop pos 1"; repeat for position 2. Every connected PawPrint gets its
own 3D graph: the pos 1 hull, the pos 2 hull in a greyish variant of its colour,
the live angle cloud while recording, the current angle point with its
projections onto the XY/XZ/YZ planes, and the X/Y/Z axes. The labels below the
grid and the graph captions show the signed distance: negative inside the hull,
positive outside.
"""

from engine import Module


class HullCalibratorDemo(Module):
    TITLE = "Hull calibrator"
    SIZE = (620, 520)
    INSTRUCTION = (
        "Click Calibrate pos 1, sweep every included PawPrint through position 1, "
        "then click Stop pos 1; repeat for pos 2."
    )

    def init(self, app):
        self.app = app
        self.window = app.window(self.TITLE, self.SIZE)
        self.window.layout("column")

        self.instruction = self.window.label(self.INSTRUCTION)
        self.instruction.configure(wraplength=580, justify="left")
        self.calibrator = self.window.paw_hull_calibrator()
        self.status = self.window.label("pos 1 distance: –    pos 2 distance: –")

        app.every(200, self._refresh_status)
        app.log("hull_calibrator_demo ready")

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
        app.log("hull_calibrator_demo stopped")
