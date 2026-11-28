"""HWL pulse files: load ``YEAHBOI!`` files, map them to B0 frames and scan folders.

An HWL file is a binary stream of pulse records, not a ready-made waveform:

* an 8-byte ASCII header ``YEAHBOI!``;
* then repeated records of four little-endian ``float32`` values:
  ``left_amp, right_amp, left_freq, right_freq``, all normalised to 0…1.

The pulse rate is fixed at 40 pulses per second (one pulse per 25 ms), so four
consecutive pulses are exactly one 100 ms B0 frame: four frequency bytes and
four intensity bytes. An HWL record is stereo, so the left and right sides are
independent signals: ``side="left"`` reads ``left_amp/left_freq`` and
``side="right"`` reads ``right_amp/right_freq``. The mapping to the protocol is
the same one the hardware uses for every other wave:

* normalised freq → Hz linearly inside ``channel_freq`` (default 10…100 Hz),
  period = ``1000 / Hz``, then compressed into the protocol byte::

      p                       if p <= 100
      (p - 100) / 5 + 100     if p <= 600
      (p - 600) / 10 + 200    otherwise

  clamped to 10…240 and truncated to an int;
* normalised amp → ``round(amp * 100 * amp_scale)``, clamped to 0…100.

The module has no dependencies beyond ``engine.waveform`` and the standard
library, so it can also be imported by the test tools without numpy.
"""

from __future__ import annotations

import struct
import warnings
from dataclasses import dataclass
from pathlib import Path

from .waveform import WaveFrame, Waveform

HEADER = b"YEAHBOI!"
PULSE_RATE = 40  # pulses per second, one pulse every 25 ms
PULSES_PER_FRAME = 4  # four pulses = one 100 ms B0 frame
RECORD = struct.Struct("<4f")  # left_amp, right_amp, left_freq, right_freq
SIDES = ("left", "right")
SIDE_AMP = {"left": 0, "right": 1}  # index of the amplitude inside a pulse record
SIDE_FREQ = {"left": 2, "right": 3}  # index of the frequency inside a pulse record
DEFAULT_CHANNEL_FREQ = (10, 100)  # Hz range for a normalised freq of 0…1
SILENCE_FREQ = 10
MIN_FREQ_CODE = 10
MAX_FREQ_CODE = 240


@dataclass
class Hwl:
    """One loaded HWL file: source path, display name and normalised pulses."""

    path: Path
    name: str
    pulses: list[tuple[float, float, float, float]]
    duration_s: float
    pulse_rate: int = PULSE_RATE

    @property
    def pulse_count(self) -> int:
        return len(self.pulses)

    @property
    def frame_count(self) -> int:
        """Number of 100 ms B0 frames, counting a padded last frame."""
        return (len(self.pulses) + PULSES_PER_FRAME - 1) // PULSES_PER_FRAME


def _clamp01(value) -> float:
    """Clamp one normalised value to 0…1; NaN and junk become 0.0."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number:  # NaN
        return 0.0
    if number <= 0.0:
        return 0.0
    if number >= 1.0:
        return 1.0
    return number


def load(path) -> Hwl:
    """Read an HWL file and return the normalised pulse list.

    Raises ``ValueError`` for a missing/short/bad header. A trailing partial
    pulse record is ignored with a ``RuntimeWarning`` (the app keeps working
    with the complete records that are there).
    """
    file = Path(path)
    data = file.read_bytes()
    if len(data) < len(HEADER):
        raise ValueError(
            f"{file.name}: not an HWL file: missing the 8-byte {HEADER.decode()} header"
        )
    if data[: len(HEADER)] != HEADER:
        raise ValueError(
            f"{file.name}: not an HWL file: expected the {HEADER.decode()} header, "
            f"got {data[: len(HEADER)]!r}"
        )

    body = data[len(HEADER) :]
    count, tail = divmod(len(body), RECORD.size)
    if tail:
        warnings.warn(
            f"{file.name}: trailing {tail} byte(s) ignored: the last pulse record is incomplete",
            RuntimeWarning,
            stacklevel=2,
        )

    pulses: list[tuple[float, float, float, float]] = []
    for index in range(count):
        left_amp, right_amp, left_freq, right_freq = RECORD.unpack_from(body, index * RECORD.size)
        pulses.append(
            (_clamp01(left_amp), _clamp01(right_amp), _clamp01(left_freq), _clamp01(right_freq))
        )
    return Hwl(
        path=file,
        name=file.stem,
        pulses=pulses,
        duration_s=len(pulses) / PULSE_RATE,
    )


def _side_indexes(side: str) -> tuple[int, int]:
    """Validate ``side`` and return the ``(amplitude, frequency)`` pulse indexes."""
    try:
        return SIDE_AMP[side], SIDE_FREQ[side]
    except (KeyError, TypeError):
        raise ValueError(
            f"unknown HWL side {side!r}: expected one of {', '.join(SIDES)}"
        ) from None


def freq_code(value, channel_freq=DEFAULT_CHANNEL_FREQ) -> int:
    """Map a normalised frequency (0…1) to the protocol period code (10…240)."""
    low, high = float(channel_freq[0]), float(channel_freq[1])
    if high < low:
        low, high = high, low
    hz = low + (high - low) * _clamp01(value)
    if hz <= 0.0:
        return MIN_FREQ_CODE
    period = 1000.0 / hz
    if period <= 100.0:
        code = period
    elif period <= 600.0:
        code = (period - 100.0) / 5.0 + 100.0
    else:
        code = (period - 600.0) / 10.0 + 200.0
    return max(MIN_FREQ_CODE, min(MAX_FREQ_CODE, int(code)))


def intensity(value, amp_scale: float = 1.0) -> int:
    """Map a normalised amplitude (0…1) to the protocol intensity (0…100)."""
    return max(0, min(100, int(round(_clamp01(value) * 100.0 * float(amp_scale)))))


def frame_values(
    hwl: Hwl,
    index: int,
    side: str = "left",
    *,
    channel_freq=DEFAULT_CHANNEL_FREQ,
    amp_scale: float = 1.0,
) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]]:
    """Build one 100 ms frame from four pulses, starting at frame ``index``.

    HWL is stereo, while a ``Waveform`` (and one B0 channel) carries a single
    signal, so ``side`` selects which half of every record is used:
    ``"left"`` reads ``left_amp/left_freq`` and ``"right"`` reads
    ``right_amp/right_freq``. Missing pulses at the end are padded with silence:
    frequency 10 and intensity 0.
    """
    amp_index, freq_index = _side_indexes(side)
    freqs: list[int] = []
    ints: list[int] = []
    start = index * PULSES_PER_FRAME
    for offset in range(PULSES_PER_FRAME):
        position = start + offset
        if position < len(hwl.pulses):
            pulse = hwl.pulses[position]
            freqs.append(freq_code(pulse[freq_index], channel_freq))
            ints.append(intensity(pulse[amp_index], amp_scale))
        else:
            freqs.append(SILENCE_FREQ)
            ints.append(0)
    return (freqs[0], freqs[1], freqs[2], freqs[3]), (ints[0], ints[1], ints[2], ints[3])


def to_waveform(
    hwl: Hwl,
    side: str = "left",
    *,
    channel_freq=DEFAULT_CHANNEL_FREQ,
    amp_scale: float = 1.0,
    loop: bool = False,
) -> Waveform:
    """Convert one side of a loaded HWL file to a ready-to-play ``Waveform``."""
    frame_count = hwl.frame_count
    if not frame_count:
        raise ValueError(f"{hwl.name}: the HWL file has no complete pulse records")
    frames = [
        WaveFrame(
            *frame_values(
                hwl, index, side, channel_freq=channel_freq, amp_scale=amp_scale
            )
        )
        for index in range(frame_count)
    ]
    return Waveform(hwl.name, frames, loop=loop)


def scan(folder) -> list[Path]:
    """Recursively find ``*.hwl`` files under ``folder``, sorted case-insensitively."""
    root = Path(folder)
    if not root.is_dir():
        return []
    files = [
        path
        for path in root.rglob("*")
        if path.suffix.lower() == ".hwl" and path.is_file()
    ]
    return sorted(files, key=lambda path: (str(path).lower(), str(path)))
