# Scripting layer: architecture design

A draft for discussion. The goal is to let an external module drive the output, react
to inputs and draw its own window without direct access to BLE. This document mixes
decisions that are implemented with ideas that are still design; each section states
its status, and anything marked "design" has no code behind it yet.

## Overview

The implemented shape is a Python class loaded from `user_logic/`, polled by `tick`,
fed by an event queue and given a single `app` facade over the engine. The rest of this
document records the original design decisions, the wave layer model and the points that
are still open — notably the intensity accumulator, incremental API and process isolation.

## Quick reference

| Area | Status | Where |
|---|---|---|
| Module is a Python class | implemented | `engine/module.py` |
| `tick` at ~20 Hz in the Tk thread | implemented | `Engine.tick_module` |
| Event pump at 10 ms | implemented | `Engine.pump_module_events` |
| ambient / temp wave layers | implemented | `CoyoteDevice` |
| Relative temp intensity (`intensity_delta`) | implemented | `CoyoteDevice.play_temp` |
| Module window with widget factories | implemented | `ui/module_ui.py` |
| Module sandbox | implemented | `engine/sandbox.py` |
| Intensity accumulator (`CoyoteIntent`) | design only | not in code |
| `app.add_intensity` / `app.set_intensity` | design only | not in code |
| `app.temp_power(delta=..., absolute=...)` | design only | not in code |
| `app.spawn(coro)` | design only | not in code |
| Wheel lock flag | design only | not in code |

## 1. Decisions (fixed)

1. **The module language is a Python class** with full access to the system. Restrictions
   and the sandbox were deferred at the time.
   > **Status:** the sandbox now exists (see [module sandbox](sandbox.md)); the original
   > concern — a module can run processes and write files — is addressed by loading every
   > module through `engine/sandbox.py`.
2. **Intensity is changed by increments.** A script mostly does `+=` / `-=`; `set` is the
   rare case (a temporary pulse, for example). The wheel increments together with the
   script; the script can disable the wheel reaction with a flag.
3. **Temp pulse**: the base ambient keeps running on its own internal clock (it does not
   freeze), and after the temp is removed it returns "as if nothing had happened".
4. **STOP** stops everything: it removes the layers, zeroes the intensity and sends the
   command.
5. **The wave format is JSON** (see below). Converters from ready DG-LAB waves are written
   separately.
6. **A temp pulse may change the intensity** — relative (a delta) or absolute.
7. **The module window is a separate `Toplevel`.**
8. **Temp and script add up**: temp sets an offset, the script moves the base, and the
   result is base + offset. Temp does not touch the base.
9. **There is always exactly one module** — the loaded one, the active session. Modules do
   not know about each other.

## 2. A module is a class

A module file is ordinary Python. The application imports it, finds a subclass of `Module`
and creates an instance.

```python
from engine import Module

class MyModule(Module):
    def init(self, app):
        """Once. A window can be created here."""

    def tick(self, app, dt_ms: float):
        """~20 times per second. Fast: no sleep, IO or network."""

    def on_button(self, app, key: str, pressed: bool): # PawPrint button (transitions only)
    def on_wheel(self, app, a: int, b: int):          # physical wheel
    def on_event(self, app, key: str, event):         # 0x5A/0x5B/0x5C
    def on_intensity(self, app, a: int, b: int):      # actual values from B1
    def shutdown(self, app):
        """Module stop: close windows, release resources."""
```

The base `Module` provides empty implementations, so every handler is optional.

## 3. Thread model

- `tick` is called **in the Tk thread** ~20 times per second (50 ms) from the shared UI
  loop.
- Events (`on_button`, `on_frame`, `on_event`, `on_wheel`, `on_intensity`) come from the
  **queue pump**: a separate 10 ms timer takes what has accumulated and calls the callbacks
  immediately. That way "pressed — blinked" does not wait for the next tick.
- The queue is filled from the BLE thread (where bleak and asyncio run) — it is the only
  crossing point between threads.
- `tick` must not sleep or block. The design reserved long work for the engine asyncio
  loop via `app.spawn(coro)`; that method is not implemented (design only).
- An exception is logged; after 10 errors the module is disabled (`ModuleHost.MAX_ERRORS`).
- Widget callbacks are wrapped in `sandbox.guard`, and timers and events arrive through
  `ModuleHost._call`, so all module code runs inside the sandbox.

## 4. Intensity accumulator (`CoyoteIntent`)

> **Design only.** No `CoyoteIntent` class and no `app.add_intensity`,
> `app.set_intensity` or `app.temp_power` exist in the code. The implemented path is
> `app.coyote.set_strength(...)` plus the relative `intensity_delta` of `play_temp`.

| Field | Written by | Read by |
|---|---|---|
| `desired_a/b` | module, wheel | the `B0` loop every 100 ms |
| `actual_a/b` | `B1` | UI, `get_intensity`, `on_intensity` |
| `wheel_locked` | module | the `B1` handler |

Rules:

- `app.add_intensity("A", +3)` — `desired += 3` (the primary way).
- `app.set_intensity("A", 42)` — `desired = 42` (rare, a temp pulse for example).
- **Wheel**: a `B1` with `seq = 0` has already been applied by the device. Compute
  `delta = actual_new - actual_prev`; if `wheel_locked`, only notify, otherwise
  `desired += delta`. The module receives `on_wheel`.
- Response to our own command (`seq` matched): `actual = payload`; if `desired` differs by
  more than the tolerance, the device corrected us (soft limit) — accept its value.
- Every 100 ms: `desired != actual` → `B0` with mode `SET`.

**Temporary power** — a separate entity on top of the base:

```python
app.temp_power(delta=+20, duration_ms=5000)     # raise by 20 and restore
app.temp_power(absolute=60, duration_ms=3000)   # hard 60 and restore
```

It adds to the base intensity and is stored in the accumulator as an offset with a
deadline; the base itself is not touched.

## 5. Pulses: layers (implemented)

```
[ ambient ]  base layer, plays in a loop, position counted from the start time
[ temp    ]  stacked on top, plays ONCE and removes itself
```

- `app.play_ambient("waves/breathing.json", "A", loop=True)` — a constant wave; `loop` is a
  property of the wave (`"loop": false` in JSON also works), looping by default.
- `app.play_temp("waves/tide.json", "A")` — one-shot: it plays out and returns to ambient.
- `app.stop_pulses()` — remove both layers.
- Ambient does not freeze: the position is `(now - started) // 100 ms`, so after a temp it
  continues "as if it had been playing".
- No layers — send silence and stop the stream.

The frame source is `WavePlayer.frame_at(now_ms) -> WaveFrame | None`. A frame is four pairs
(frequencies, intensities) for one 100 ms window. Generators — a sine on frequency, random
values, a reaction to acceleration — will land here later.

## 6. Wave file format

```json
{
  "name": "Breathing",
  "loop": true,
  "frames": [
    {"freq": [10, 10, 10, 10], "int": [0, 0, 0, 0]},
    {"freq": [10, 10, 10, 10], "int": [20, 20, 20, 20]}
  ]
}
```

One element = one 100 ms window = four pairs of 25 ms. Ready files: `waves/breathing.json`,
`waves/tide.json`, `waves/beep.json`. `"extended": true` widens the frequency clamp to
1…255 (see [waves and sensation](waves.md)). A converter from `coyote/v3/example.md` is
trivial: byte string → freq/int.

## 7. Module window

`init` is called in the Tk thread, so the window is created directly:

```python
def init(self, app):
    win = app.window("Calibration", (320, 240))   # separate Toplevel
    ...
    app.after(100, self._tick_ui)
```

`app.window()` also exposes `body` (an empty frame) and closes the window on `shutdown`.

> **Pre-sandbox design note:** the example used raw `ttk` widgets on `win.body`
> (`ttk.Scale(win.body, ...)`). Under the current sandbox a module cannot import `tkinter`,
> so modules use the built-in widget factories instead — `win.slider(...)`,
> `win.field(...)`, `win.button(...)` and the rest of the [module API](module_api.md).

## 8. Light

`app.pawprint(key)` gives access to `set_led(color)` / `set_led_blink(c1, c2, speed)`.
Each PawPrint has its own main-indicator colour (by key number) — visible both in the UI and
on the device.

## 9. Safety

- **STOP has priority**: it removes the layers, sets the intensity to 0 and sends 0/0.
  The design intent is that the module also receives `on_intensity(0, 0)`.
  > **Implemented behaviour:** `disable_output()` zeroes the device state and sends `B0`.
  > `on_intensity` is queued from `B1` updates, so a STOP does not itself synthesize
  > `on_intensity(0, 0)` today.
- The soft limit clamps everything the module asks for.
- `tick` is under a timer: the design threshold is 20 ms; today
  `Engine.tick_module` logs a warning when a tick takes more than 500 ms.
- The module gets no BLE client — only the `app` facade; devices are reached through
  `CoyoteDevice` / `PawPrintDevice` wrappers.

## 10. Event latency (implemented)

Buttons are **not polled** — the device sends a D0 frame every 100 ms itself, and the frame
already contains the press flag. Our contribution to latency is delivery only.

```
t=0        physical press
t=0…100    wait for the next D0 frame (the device sends every 100 ms)
t≈+20      the frame travels over BLE (connection interval)
t≤+10      the pump takes the event from the queue and calls on_button
```

Total from press to module reaction: **20…130 ms, usually ~70 ms**. The lower bound is the
physics of the protocol (a frame every 100 ms).

It works like this: `tick` runs at 20 Hz for periodic logic, and events are served by a
10 ms pump (`engine.pump_module_events`, called from the UI). When the queue is empty, that
is one `get_nowait()` and a return.

## 11. Test session

`user_logic/button_blink.py` — a state-persistence check: while the button is pressed the
lights blink between the selected colour and off; released — they go dark; every new press
takes the next colour in the ring.

`user_logic/wave_demo.py` — waves: ambient Breathing in a loop, a button press plays temp
Tide once, and after it Breathing returns.

To run: press **Load module…** and pick the file, then press `Start`; `Stop` unloads the
module.

## 12. Module editor

`ui/editor_window.py` — a separate window (the **Edit…** button): line numbers, Pygments
highlighting, `Ctrl+Space` completion through Jedi (cache in `.jedi_cache/` next to the
project), `Ctrl+Shift+Space` signature hints, `Ctrl+S` to save.

There is deliberately no hot reload: while the session is running on this file, editing and
saving are locked and a banner warns about it. The order is: `Stop` → edit → `Start`.

## See also

- [Module API](module_api.md) — the `app` surface these notes describe.
- [Module sandbox](sandbox.md) — what "untrusted module" means in practice.
- [Waves and sensation](waves.md) — the JSON format and the numbers behind it.
- [numpy frames](frames.md) — the live-frame DSL behind `append_waveform`.
- [Coyote 3.0 protocol](coyote_v3.md) — `B0`, `BF` and `B1` underneath the layer model.
