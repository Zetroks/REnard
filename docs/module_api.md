# Module API

This is the reference for everything a session module can call, written as
"signature plus what it does". A module never touches BLE directly: it receives
the `app` object and reaches devices, waves, timers and its window through it.

## Overview

One module runs per session. REnard imports the file, finds a `Module` subclass,
creates one instance and then calls, in the Tk thread: `init` once, `tick` about
20 times per second, the `on_*` handlers as events arrive, and `shutdown` when the
session stops. Because all callbacks run in the Tk thread, a module may create its
window directly from `init`.

## Quick reference

| `app` member | Purpose |
|---|---|
| `pawprint(key)` / `pawprints()` / `coyote` | reach connected devices |
| `log(message)` | write a line to the engine log |
| `play_ambient(...)` / `play_temp(...)` | start the looping or the one-shot wave layer |
| `play_hwl(...)` | play a stereo HWL pulse file (40 pulses/s): left → A, right → B |
| `hwl_tree(...)` | nested directory/file tree for the HWL library |
| `is_ambient_playing(...)` / `is_temp_playing(...)` | query the wave layers |
| `stop_pulses()` | remove both layers on both channels |
| `append_waveform(...)` / `append_waveforms(...)` | push live 100 ms frames |
| `pending_frames(...)` / `clear_waveform(...)` | pace and reset the live queue |
| `frequency_color(freq)` | colour for a frequency value, for custom drawing |
| `reset_trigger(key)` | send `0x5F` to a PawPrint |
| `window(...)` | create the module window |
| `after(...)` / `every(...)` / `cancel(...)` | timers |

## 1. Module class

```python
class Module:
    def init(app)                      # once, when the session loads
    def tick(app, dt_ms)               # ~20 times per second; must be fast
    def on_button(app, key, pressed)   # button press/release (transitions only)
    def on_frame(app, key, frame)      # every D0 frame (~100 ms): colour, angles, battery
    def on_event(app, key, event)      # 0x5A/0x5B/0x5C events (trigger/untrack/param)
    def on_wheel(app, a, b)            # physical Coyote wheel (B1 with seq = 0)
    def on_intensity(app, a, b)        # any change of the actual intensity
    def shutdown(app)                  # session stop: turn lights off, drop waves
```

`key` is a string such as `"pawprint-1"`. `pressed` is `True` on press and `False` on
release.

## 2. The session object

### 2.1 Devices and logging

```python
def pawprint(key) -> PawPrintDevice | None   # device by key
def pawprints() -> list[str]                 # keys of all connected PawPrints
@property coyote -> CoyoteDevice | None      # the stimulator, if connected
def log(message)                             # a line in the engine log, prefixed [module]
def frequency_color(freq) -> str             # hex colour for a frequency: 10 — red, 240 — green
```

### 2.2 Waveform layers

```python
def play_ambient(source=None, channel="A", loop=True)
# the channel's constant wave: a .json path or a Waveform; source=None removes the wave
def play_temp(source=None, channel="A", intensity_delta=0)
# temporary wave: plays ONCE, then returns to ambient; source=None removes it
# intensity_delta — how much to change the channel intensity for the duration
#                    (the base value is restored afterwards)
def is_ambient_playing(channel="A") -> bool  # is the channel's constant wave running
def is_temp_playing(channel="A") -> bool     # is the one-shot wave running now
def stop_pulses()                            # remove both waves on both channels
def play_hwl(path, loop=True, amp_scale=1.0, both=True, channel="A") -> bool
# load a YEAHBOI! HWL stereo pulse file and play it as ambient waves;
# relative paths resolve against the project root. Four 25 ms pulses make one
# 100 ms B0 frame. HWL records carry two signals: with both=True the left side
# plays on channel A and the right side on channel B (two ambient waves from
# one load; channel is ignored). both=False plays only the left side on
# `channel` (default A), which keeps the old single-channel behaviour.
# Returns False when the file is missing/invalid or no Coyote is connected.
# A complete example is user_logic/hwl_tree.py (file tree) and
# user_logic/hwl_player.py (file board).
```

Channels are independent: A and B can run different waves at the same time.

### 2.3 HWL files

```python
def hwl_files() -> list[Path]                 # *.hwl under "HWL (v2 Yin)" (or the project root)
def load_hwl(path) -> Hwl | None              # parse a YEAHBOI! file, None when invalid
def hwl_frame(data, index, side="left", *, amp_scale=1.0) -> (freqs, ints) | None
# one 100 ms frame from four pulses; side="left" uses left_amp/left_freq and
# side="right" uses right_amp/right_freq; the last frame is padded with silence
def hwl_tree(folder=None) -> list[dict]
# nested file tree grouped by directory segments relative to the scan root:
# {"name", "path", "is_dir", "children": [...]} (files omit "children");
# directories come first, then files, both case-insensitively sorted. Pass the
# result straight to win.file_tree(...). Module code has no filesystem access,
# so this is the supported way to browse HWL folders.
```

### 2.4 Timers

```python
def after(delay_ms, callback) -> int         # one-shot timer
def every(interval_ms, callback) -> int      # repeating timer
def cancel(timer_id)                         # drop a timer
```

Timers live on the engine loop and the callback runs in the Tk thread (like `tick`).
When the session stops, all of the module's timers are cancelled automatically, so no
callbacks are left hanging.

## 3. Live frames (dynamic waves)

A module can compute its own signal — sines, for example — and push frames into the
queue that the `B0` loop drains:

```python
import math

def tick(self, app, dt_ms):
    self.time += dt_ms / 1000.0
    if app.pending_frames("A") > 3:      # do not build up latency
        return
    freq = [int(20 + 5 * math.sin(self.time * 11 + i)) for i in range(4)]
    level = [int(60 + 20 * math.sin(self.time * 1.9))] * 4
    app.append_waveform(freq, level, "A")     # one frame = one 100 ms window
```

| Method | What it does |
|---|---|
| `append_waveform(freqs, ints, channel="A")` | add one frame: 4 frequencies (1…255) and 4 intensities (0…100); `False` if no Coyote is connected |
| `append_waveforms(frames, channel="A")` | add a batch `[(freqs, ints), ...]`; also returns `bool` |
| `pending_frames(channel="A") -> int` | frames not played yet — for pacing |
| `clear_waveform(channel="A")` | clear the queue |

Source priority per channel: **temp → live queue → ambient → silence**. The queue holds up
to 100 frames (10 seconds); on overflow the oldest frame is dropped so latency does not
grow. The `B0` loop is shared, so adding frames does not break the rhythm.

> ⚠️ **Do not spin an unbounded `while` loop in `tick`.** If no Coyote is connected,
> `append_waveform` returns `False` and `pending_frames` returns `0`: a
> `while pending < 3` condition never becomes true and the application hangs (the tick runs
> in the Tk thread). Check the device and bound the iteration count instead:
>
> ```python
> def tick(self, app, dt_ms):
>     if app.coyote is None:
>         return
>     for _ in range(3):
>         if app.pending_frames("A") >= 3:
>             break
>         if not app.append_waveform(freqs, ints, "A"):
>             break
> ```

A full example is `user_logic/sine_demo.py`.

## 4. PawPrint trigger reset

If the device was configured by the mobile app, it may have a trigger mode selected.
On connect REnard always sends `0x50` in no-trigger mode, so the app's configuration is
replaced by ours. The accumulated parameter can be zeroed separately:

```python
app.reset_trigger("pawprint-1")   # command 0x5F
```

The command resets the trigger parameter to 0 but does not clear active states — if the
trigger already fired, it has to be turned off by the mode itself (`0x50` no-trigger).

## 5. Module window

`app.window(...)` creates a separate `Toplevel` and returns it. Create it in `init`
(that is the Tk thread). All windows are closed automatically when the session stops.
Closing a window from the title bar stops the session (the module gets `shutdown`).
The full widget catalogue with one-line descriptions is [Module UI](ui.md).

```python
win = app.window("Calibration", (420, 420))
win.layout("grid")        # "grid" (default, square grid) | "column" | "row" | "free"
```

### 5.1 Layout

| Mode | Result |
|---|---|
| `grid` | square grid, `round(sqrt(count))` columns (default) |
| `column` | one widget per row |
| `row` | one widget per column |
| `free` | manual placement through `win.free(...)` |

`win.free(widget, x, y, w, h)` places a widget in fractions of the window (0…1) and
switches the window to free mode.

In `column` mode rows share the height equally by default. After creating a widget,
`win.add_row(widget, weight=0)` overrides its row weight: `weight=0` keeps a compact
header at its natural height, `weight=1` makes a file tree or board take all remaining
space. A widget added by a factory is not duplicated.

```python
win.layout("column")
header = win.group("", compact=True)
win.add_row(header, weight=0)
win.add_row(win.file_tree(app.hwl_tree()), weight=1)
```

### 5.2 Widgets

| Method | What it gives |
|---|---|
| `win.touchpad(caption, on_enter, on_leave, on_touch, on_release)` | pad reporting coordinates 0…1 |
| `win.button(text, on_click, on_press, on_release, width=None, compact=False)` | button |
| `win.field(caption, value, minimum, maximum, step, on_change)` | LCD counter with a caption (alias `win.lcd`) |
| `win.slider(caption, value, minimum, maximum, step, decimals, on_change)` | smooth control |
| `win.bar(caption, value, maximum)` | indicator bar, `set()` / `get()` |
| `win.pill(caption, options, value, on_change)` | switch between options |
| `win.paw_selector(caption, on_change)` | pick one PawPrint by colour |
| `win.paw_calibrator(caption, on_change)` | two-position angle calibration panel |
| `win.paw_hull_calibrator(caption, on_change)` | two-position 3D convex-hull calibration panel |
| `win.label(text, **style)` | text row; `muted=True`, custom `font=...` |
| `win.canvas(height=70)` | empty dark canvas for custom drawing |
| `win.progress(length=400, maximum=100, on_seek=None, on_seek_done=None)` | determinate progress bar; click/drag to seek, `set(value)`, `seek(fraction)`, `fraction` |
| `win.scroll(height=280)` | scrollable column with the same factories inside |
| `win.file_tree(tree, on_file=None)` | collapsible, scrollable file tree; see 5.10 |
| `win.group(caption, layout="column", compact=False)` | container with the same factories inside |
| `win.add_row(widget, weight=0)` | explicit grid row weight in `column` mode |
| `win.layout(mode)` | rebuild the layout |
| `win.free(widget, x, y, w, h)` | manual placement in fractions 0…1 |
| `win.on_close(callback)` / `win.close()` / `win.closed()` | window close handling |

### 5.3 Touchpad

```python
pad = win.touchpad("Zone", on_touch=lambda x, y: print(x, y))
pad.relative(120, 40)        # -> (0.6, 0.45) for a 200×90 pad
pad.get_rel_mouse_pos()      # last position in fractions 0…1
```

### 5.4 Button and field

A button calls `on_click` on release inside it, and `on_press` / `on_release` on the
actual press and release. A field has `field.get()` and `field.set(value, notify=False)`;
`on_change(value)` fires when the value changes.

### 5.5 Slider, bar, pill and progress

A slider has `slider.get()` and `slider.set(value, notify=False)`; the value is rounded by
`step` and formatted with `decimals` places, and one wheel notch is one step.

A bar has `bar.set(value)` and `bar.get()`.

A pill has `pill.get()` and `pill.set(value, notify=False)`.

A progress bar is seekable when callbacks are supplied:

```python
progress = win.progress(400, 100, on_seek=lambda fraction: seek(fraction))
```

`on_seek(fraction)` fires on a click and on every drag step while the button is held;
`on_seek_done(fraction)` fires on release. Both receive a position in 0…1, and the bar
updates its own value live during the drag. `progress.set(value)` accepts 0…100,
`progress.seek(fraction)` moves the bar programmatically and `progress.fraction` returns
the current 0…1 position. Without callbacks the widget is an ordinary progress bar and
modules that only call `progress.configure(value=...)` keep working.

### 5.6 PawPrint selector

`selector.get() -> key|None` and `selector.set(key, notify=False)`. The chips refresh
themselves when devices connect or disconnect. A chip colour is the colour of the device's
main indicator.

### 5.7 Groups

`win.group("Caption")` is a container with the same methods inside (`group.field(...)`,
`group.button(...)`, ...); in the window layout a group occupies one cell.

### 5.8 Calibration panel

`win.paw_calibrator("Caption")` calibrates PawPrint positions from their angles. The public
methods are `included_keys()`, `set_included(key, included=True)`, `ranges()`,
`distance(position)`, `distances()` and `refresh()`; `on_change()` fires when a box or the
included set changes.

### 5.9 3D hull calibration panel

`win.paw_hull_calibrator("Caption")` records the full `angle_x`/`angle_y`/`angle_z` cloud
for each position. Every connected PawPrint gets its own 3D graph in a grid
(`calibrator.canvases[key]`): the pos 1 convex hull in the indicator colour, the pos 2
hull in a greyish variant of that colour, live dots while recording, the current angle
point as a bright dot with hollow projections onto the XY/XZ/YZ planes and dashed guide
lines, plus the X/Y/Z axes. It has the same public methods as the calibration panel:
`included_keys()`, `set_included(key, included=True)`, `ranges()`, `distance(position)`,
`distances()` and `refresh()`, plus `pos_buttons` and the `_start_calibration(position)` /
`_stop_calibration()` helpers. `ranges()` returns the raw clouds:
`{key: {"pos1": [(x, y, z), ...], "pos2": [...]}}`.

The distance is negative inside the hull (the distance to the nearest facet plane) and
positive outside (the distance to the nearest cloud vertex). Aggregation is the same as in
the box panel: if any device is outside, only positive values are summed; otherwise the
negative values are summed. With no calibration the value is `None` and the label shows an
en dash.

A complete example is `user_logic/hull_calibrator_demo.py`.

A complete example for the box panel is `user_logic/ui_demo.py`.

### 5.10 File tree

`win.file_tree(tree, on_file=None)` builds a collapsible file tree in a dark
canvas + scrollbar viewport (the mouse wheel works). `tree` is a nested list of
dicts, exactly what `app.hwl_tree(...)` returns:

```python
{"name": "Folder", "path": "C:/files", "is_dir": True, "children": [...]}
{"name": "file.hwl", "path": "C:/files/file.hwl", "is_dir": False}
```

Directories show `▸` / `▾` and toggle their children when clicked; files show an
icon (`♪` for `.hwl`) and call `on_file(path)`. Only the root level is built up
front, so a library with thousands of files opens fast. The public methods are
`expand(path)`, `collapse(path)`, `nodes()` (built path → row widget),
`is_expanded(path)` and `refresh(tree)` for tests and programmatic control.

```python
win = app.window("HWL tree", (760, 620))
tree = win.file_tree(app.hwl_tree(), on_file=lambda path: app.play_hwl(path))
```

A complete example is `user_logic/hwl_tree.py`; the list-based variant is
`user_logic/hwl_player.py`.

## 6. PawPrintDevice

```python
def set_led(color: LedColor)                  # 0x70 <color>: constant shoulder-light colour
def set_led_blink(c1, c2, speed)              # 0x70 <c1> <c2> <speed>; speed: 1 slow, 2 fast, 3 stop
def reset_param()                             # 0x5F: reset the current trigger parameter to 0

@property connected -> bool                   # is the connection alive
@property battery -> int | None               # level from 0x51
@property raw_frame -> RawFrame | None        # the last D0 frame
@property indicator_color -> int | None       # current main-indicator colour

def on_raw(callback)                          # subscribe: callback(RawFrame)
def on_event(callback)                        # subscribe: callback(DeviceEvent)
```

## 7. CoyoteDevice

```python
def set_strength(channel, value)              # absolute intensity 0..200 (clamped by the soft limit)
def add_strength(channel, step)               # += step
def reduce_strength(channel, step)            # -= step

@property intensity_a, intensity_b -> int     # actual values from B1
@property streaming -> bool                   # is a wave running now
@property battery -> int | None

def set_soft_limit(channel, value)            # 0..200, sent with BF
def set_frequency_balance(channel, value)     # 0..255, parameter 1 (BF)
def set_intensity_balance(channel, value)     # 0..255, parameter 2 (BF)

def play_ambient(waveform, channel="A", loop=True)       # takes a Waveform, not a path; None removes
def play_temp(waveform, channel="A", intensity_delta=0)  # one-shot; None removes
def is_ambient_playing(channel="A") -> bool
def is_temp_playing(channel="A") -> bool
def stop_pulses()                                    # silence on both channels
def disable_output()                                 # stop: intensity 0/0 + silence
```

## 8. LedColor (IntEnum)

```python
LedColor.OFF, YELLOW, RED, PURPLE, BLUE, CYAN, GREEN, WHITE
```

The values are plain ints (0…7), so a colour can be passed anywhere an int is expected.

## 9. Waveforms and frames

```python
Waveform.load(path) -> Waveform              # from JSON: {"name", "loop", "frames": [{"freq": [4], "int": [4]}]}
Waveform.constant(freqs, ints, name="manual", extended=False)  # one frame, looped
Waveform(name, frames, loop=True, extended=False)              # from ready WaveFrame objects

WaveFrame(freqs=(…4…), ints=(…4…))           # 4 pairs per 100 ms window
```

A frame is one 100 ms output window: four frequency values (10…240, a compressed period
code: 10 = 10 ms, 240 = 1000 ms) and four intensity values (0…100). `extended=True` allows
frequencies below 10 (down to 1); the protocol documents only 10…240, so extended values are
an experiment — see [waves and sensation](waves.md).

## 10. Incoming data

```python
RawFrame:
    color: int            # 0..7, main-indicator colour
    sequence: int         # frame number, 0..255
    button_pressed: bool
    acceleration: int     # 0..255
    angle_x, angle_y, angle_z: int   # -128..127 (signed)
    external_voltage: int # 0..210 -> 0.00..2.10 V

DeviceEvent:
    kind: str             # "activate" | "deactivate" | "param_change"
    event_id: int
    param: int
```

## 11. Not available yet

```python
app.add_intensity(channel, delta)   # increment through an intermediate accumulator
```

A temporary intensity change already exists — through `intensity_delta` on `play_temp`.

## See also

- [Coyote 3.0 protocol](coyote_v3.md) — what `CoyoteDevice` sends over BLE.
- [Module UI](ui.md) — the widget and layout catalogue for module windows.
- [numpy frames](frames.md) — building live frames with `engine.Frame`.
- [Waves and sensation](waves.md) — the waveform JSON format and what the numbers feel like.
- [Module sandbox](sandbox.md) — the restrictions a module runs under.
- [Scripting layer](scripting.md) — the design notes behind the session model.
