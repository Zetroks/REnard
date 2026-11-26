# numpy frames (`engine.frame.Frame`)

A `B0` frame is 100 ms of output split into four slots of 25 ms (four
frequency/intensity pairs). `Frame` exposes those slots as numpy arrays and adds a
small DSL for composing them: signals, arithmetic and clamping.

## Overview

`engine/frame.py` is a thin layer over numpy. A module builds a `Frame` in `tick`,
adds signals to its `freq` and `amp` arrays, and calls `send`, which puts the frame
into the channel's live queue. The same arrays can be post-processed with plain
numpy (`np.clip`, `np.convolve`, masks).

## Quick reference

| Member | Meaning |
|---|---|
| `Frame(t, *, freq=0, amp=0)` | new frame starting at time `t` |
| `frame.t` | slot times: `[t, t+0.025, t+0.05, t+0.075]` |
| `frame.freq` / `frame.amp` | numpy arrays of length 4 |
| `frame.time` | start time of the frame |
| `frame.add_freq(x)` / `frame.add_amp(x)` | add to frequency / amplitude |
| `frame += x` / `frame -= x` | add to / subtract from the amplitude |
| `frame *= k` | multiply frequency and amplitude |
| `frame.clamped()` | copy clipped to 1…255 / 0…100 |
| `frame.freqs` / `frame.ints` | int lists for `append_waveform` |
| `frame.send(app, channel)` | push the frame; `False` if no Coyote is connected |

## 1. Creating and sending a frame

```python
from engine import Frame

frame = Frame(t, freq=50, amp=60)          # base for all 4 slots
frame.add_freq(frame.sin(1.0) * 20)        # frequency: 1 Hz sine, amplitude 20
frame += frame.sin(1.5, phase=1.0) * 25    # += adds to the amplitude
frame += frame.noise(3)                    # noise ±3
frame.send(app, "A")                       # into the channel's live queue
```

## 2. Fields

| Field | What it is |
|---|---|
| `frame.t` | slot times: `[t, t+0.025, t+0.05, t+0.075]` |
| `frame.freq` | numpy array of frequencies (period in ms, 1…255) |
| `frame.amp` | numpy array of intensities (0…100) |
| `frame.time` | start time of the frame |

## 3. Signals

Every method returns a numpy array with four slots; `amp` is the amplitude and `phase`
is a shift in radians.

| Method | Shape |
|---|---|
| `sin(hz, phase=0, amp=1)` | sine: `amp · sin(2π·hz·t + phase)` |
| `cos(hz, phase=0, amp=1)` | cosine |
| `saw(hz, phase=0, amp=1)` | sawtooth, −1…1 |
| `square(hz, phase=0, amp=1)` | square wave, strictly ±amp |
| `triangle(hz, phase=0, amp=1)` | triangle, −1…1 |
| `noise(amount=1, kind="uniform")` | noise: `uniform` or `normal` |
| `ramp(start=0, end=1)` | linear ramp across the slots |
| `beat(hz1, hz2, amp=1)` | beats of two sines |
| `lfo(hz, low, high, phase=0)` | sine stretched into `low…high` |
| `const(value)` | constant |
| `scale(values)` | stretch an arbitrary list across the four slots |

`hz` is in "wall-clock" hertz: 1 Hz is one period per second, that is 10 frames. Each slot
lasts 25 ms, so 1 Hz barely moves between slots; for movement inside a frame use 5–20 Hz.

## 4. Composition and output

| Method | What it does |
|---|---|
| `add_freq(values)` | add to the frequency (accepts an array or a number) |
| `add_amp(values)` | add to the amplitude |
| `frame += x` | same as `add_amp` — for the main signal |
| `frame -= x` | subtract from the amplitude |
| `frame *= k` | multiply both the frequency and the amplitude |
| `clamped()` | copy with clipped values (1…255 / 0…100) |
| `freqs` / `ints` | integer lists of 4 for `append_waveform` |
| `send(app, channel)` | send the frame; `False` if no Coyote is connected |

## 5. Pacing

A frame is 100 ms and `tick` runs 20 times per second. Keep the queue at 2–3 frames:

```python
def tick(self, app, dt_ms):
    if app.coyote is None:
        return
    for _ in range(3):
        if app.pending_frames("A") >= 3:
            break
        if not self.build(self.next_time).send(app, "A"):
            break
        self.next_time += 0.1
```

That way the sliders still affect the output (latency ≤ 300 ms) and the queue does not
grow.

## 6. numpy

`numpy` is not required by the application: `engine/frame.py` imports it only when a
`Frame` is created and raises a clear error without the package. It is listed in
`requirements.txt`, and a copy lives in `_vendor/`, so `run.bat` works without installing
anything.

## 7. Example

`user_logic/numpy_lab.py` is a complete example: two sets of sliders, a signal-shape
selector and a preview of the last frame.

## See also

- [Module API](module_api.md) — where the frames go (`append_waveform`, `pending_frames`).
- [Waves and sensation](waves.md) — what the frequency and intensity values mean.
- [Coyote 3.0 protocol](coyote_v3.md) — the `B0` frame these slots fill.
- [Scripting layer](scripting.md) — the design notes on live frames and layers.
