<p align="center">
  <img src="docs/logo.png" alt="REnard" width="220">
</p>

# REnard

[![Build](https://github.com/Zetroks/REnard/actions/workflows/build.yml/badge.svg)](https://github.com/Zetroks/REnard/actions/workflows/build.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-00c2a8.svg)](LICENSE)

> [!CAUTION]
> **IMPORTANT DISCLAIMER** REnard is a free hobbyist app that carries no warranty,
> and we accept no liability. Any use of the app and any use of electronic
> stimulation ("estim") devices is at your own risk.
>
> Electrical stimulation is not risk-free. Follow your device manufacturer's
> instructions, start at low intensity, never place electrodes above the waist,
> and keep a way to stop the output (the big **STOP** button) within reach.
> Do not use the app while driving, operating machinery or otherwise unable to
> react to the output.

> [!WARNING]
> **Custom modules run user code.** REnard loads Python modules from `user_logic/`.
> They are sandboxed (import allowlist, stripped builtins, AST checks, an audit hook),
> but that is in-process isolation, not a hard security boundary — a module can still
> read files or hang the UI. Only run modules you understand or trust.
> See [`docs/sandbox.md`](docs/sandbox.md).

**REnard** is a Windows GUI controller for the DG-LAB Coyote 3.0 and PawPrint 1.1,
written in Python with tkinter: BLE control, JSON waveforms, user modules with their
own windows, a hardware-free simulator and a module sandbox.

![REnard main window](docs/images/main_log_preview.png)

## Features

- **Coyote 3.0** — BLE V3: auto-discovery, channels A/B, LCD intensity (`−` / `+` / wheel),
  soft limits and balances (`BF`), 100 ms `B0` pulse stream, `B1` acknowledgements
  (including the physical wheel), instant STOP.
- **PawPrint 1.1** — `D0` frames (button, acceleration, angles, voltage), shoulder
  lights, a distinct indicator colour per unit, trigger reset (`0x5F`).
- **Waveforms** — JSON frames, looping ambient, one-shot temp with return to ambient,
  independent source per channel.
- **HWL player** — load stereo `YEAHBOI!` pulse files (40 pulses/s, the Yin library):
  `app.play_hwl(...)` sends the left side to channel A and the right side to channel B.
  Browse the library in the collapsible **file tree** showcase
  (`user_logic/hwl_tree.py`), or use the scrollable file board in
  `user_logic/hwl_player.py`, both with a click-to-seek progress bar, a compact
  transport header and live stereo playback; the file tree/board fills the window.
- **Modules** — `Module` class with `init/tick/on_*/shutdown`, a module window
  (touchpad, buttons, LCD, sliders, bars, pills, groups, PawPrint picker, canvas),
  timers (`app.after` / `app.every`) and live frames (`app.append_waveform`).
- **numpy DSL** — `frame = Frame(t, freq=50, amp=60); frame += frame.sin(1.5) * 25 + frame.noise(3)`.
- **Simulator** — virtual Coyote and PawPrints with intensity sliders, scopes, button,
  acceleration, angle gizmo and colour: develop without hardware.
- **Module editor** — Pygments highlighting, Jedi completion, signature hints, line
  numbers, IDE-style navigation, save blocked while a session is running.
- **Log panel** under the PawPrint strips — captures stdout/stderr and works in the
  windowless exe.
- **Sandbox** — import allowlist, stripped builtins, AST checks and a runtime audit
  hook; the attack catalogue is in [`docs/sandbox.md`](docs/sandbox.md).

## Screenshots

| Device panels | Module window |
|---|---|
| ![Panels](docs/images/panel_preview.png) | ![Module window](docs/images/module_ui_preview.png) |

| Simulator | numpy lab |
|---|---|
| ![Simulator](docs/images/simulator_preview.png) | ![numpy lab](docs/images/numpy_lab_preview.png) |

| Module editor |
|---|
| ![Editor](docs/images/editor_preview.png) |

## Quick start

### Prebuilt

| Build | Path |
|---|---|
| exe (no console) | `dist/estim/estim.exe` together with the `_internal` folder |
| portable folder | `dist/estim-portable/run.bat` |

Both run without an installed Python. `waves/` and `user_logic/` next to the exe are
plain folders — edit them freely.

> Do not move `estim.exe` away from `_internal`, or it fails with
> "Failed to load Python DLL".

### From source

```bash
run.bat            # creates .venv, installs dependencies, runs main.py
```

or manually:

```bash
pip install -r requirements.txt
python main.py
```

`main.py` appends `_vendor/` to `sys.path` (an installed package still wins), so the
app can run without installing the SDK.

## Project layout

```
main.py              entry point
run.bat              launcher: creates .venv, installs deps, starts main.py
engine/              devices, BLE protocols, waveforms, modules, sandbox
  device.py          CoyoteDevice / PawPrintDevice, frame parsing
  engine.py          Engine: scanning, connecting, state, module session
  module.py          Module / ModuleApp / ModuleHost
  waveform.py        waveforms, frame queue, player
  frame.py           numpy frame DSL
  simulator.py       virtual devices
  sandbox.py         module sandbox
  logbus.py          output bus for the log panel
ui/                  panels, editor, module window, simulator window
waves/               JSON waveforms (breathing, tide, beep)
user_logic/          example modules (wave_lab, numpy_lab, ui_demo, ...)
docs/                protocol notes, module API, waveforms, numpy frames, security
tools/               offline checks and preview renderers
_vendor/             local dependency copies (not tracked by git)
```

## Modules

One module per session: **Load module…** picks a file, **Start** runs it, **Stop**
unloads it. A minimal module:

```python
from engine import Module

class MyModule(Module):
    def init(self, app):
        self.window = app.window("My module", (320, 240))
        self.power = self.window.field("Power", 0, 0, 100)

    def tick(self, app, dt_ms):
        pass

    def on_button(self, app, key, pressed):
        if pressed and app.coyote is not None:
            app.coyote.set_strength("A", self.power.get())
```

Full reference: [`docs/module_api.md`](docs/module_api.md). Examples live in
`user_logic/`; the template is `user_logic/example.py`.

## Waveforms

```json
{
  "name": "Tide",
  "loop": true,
  "frames": [
    {"freq": [40, 40, 40, 40], "int": [10, 20, 30, 40]},
    {"freq": [60, 60, 60, 60], "int": [40, 30, 20, 10]}
  ]
}
```

`freq` is a period in milliseconds (`10` = 100 Hz, `240` ≈ 1 Hz); `int` is `0…100`.
Sensation notes and composition rules: [`docs/waves.md`](docs/waves.md).

## Documentation

The index is [`docs/README.md`](docs/README.md); the table below lists each document directly.

| File | About |
|---|---|
| [`docs/coyote_v3.md`](docs/coyote_v3.md) | Coyote 3.0 protocol: `B0`, `BF`, `B1`, frequency mapping |
| [`docs/module_api.md`](docs/module_api.md) | module API: `app`, devices, waveforms, window, timers, frames |
| [`docs/frames.md`](docs/frames.md) | numpy DSL `engine.Frame`: signals, composition, pacing |
| [`docs/waves.md`](docs/waves.md) | frequency/intensity → sensation, presets, rules |
| [`docs/sandbox.md`](docs/sandbox.md) | module security model, attack catalogue, limits |
| [`docs/scripting.md`](docs/scripting.md) | scripting layer design notes and roadmap |

## Tests

All checks are offline and need no hardware:

```bash
python tools/smoke_pawprints.py   # PawPrint protocol: commands, frames, events
python tools/smoke_engine.py      # Engine: scan, both devices, B0/BF/B1, STOP
python tools/smoke_panel.py       # device panels
python tools/smoke_coyote_ui.py   # LCD counters and Coyote panel
python tools/smoke_module.py      # module layer, timers, session
python tools/smoke_module_ui.py   # module window widgets, layouts, wheel
python tools/smoke_waveform.py    # waveforms: ambient, temp, live frames
python tools/smoke_frame.py       # numpy frame DSL
python tools/smoke_sandbox.py     # sandbox attack catalogue
python tools/smoke_simulator.py   # virtual devices
python tools/smoke_log.py         # log panel and output capture
python tools/smoke_editor.py      # editor: highlighting, Jedi, blocking
python tools/smoke_state.py       # state persistence
```

Interface previews are regenerated by `tools/preview_*.py` (requires Pillow).

## Build

```bash
python tools/build_portable.py    # dist/estim-portable/: sources + venv + _vendor
tools\build_exe.bat               # dist/estim/estim.exe: PyInstaller onedir, no console
```

Both builds ship the REnard icon (`assets/icon.ico`) and the window icon is embedded in
the exe. CI (`.github/workflows/build.yml`) repeats the same steps on every push to
`main` and attaches `REnard-win64.zip` to releases for `v*` tags.

`build_exe.bat` installs PyInstaller, builds the onedir bundle, copies `waves/`,
`user_logic/` and `docs/` next to the exe, writes a readme, and removes the
intermediate `build/` folder.

## Security

Modules are untrusted code, so loading goes through the sandbox: import allowlist,
stripped builtins, AST checks (dunder attributes, `.format`, numpy file helpers) and a
runtime audit hook. That blocks process spawning, networking, file writes, the registry,
DLL loading and introspection-based escapes. Boundaries and residual risks are described
in [`docs/sandbox.md`](docs/sandbox.md): a hard guarantee requires a separate process,
and that plan is there too.

## Hardware and protocols

- **Coyote 3.0** — BLE V3: service `0x180C`, write `0x150A`, notify `0x150B`, battery
  `0x1500`. Commands `B0` (20 bytes every 100 ms), `BF` (soft limits and balances,
  write-only — resent after every reconnect), `B1` (actual intensities).
- **PawPrint 1.1** — via the `dg_lab_devices` SDK plus a protocol-accurate raw mode:
  after connecting send `50 <color> 00` + zeros (no trigger), then
  `50 <color> D0 01` + zeros. SDK 0.1.0 omits the mandatory `01` byte, hence the
  `_ProtocolPawPrints` subclass.

## Contributing

Agent/pair-programming checklist for this repo lives in
[`.dsh/skills/renard-showcase/SKILL.md`](.dsh/skills/renard-showcase/SKILL.md):
sandbox-safe imports, English UI, tests, docs, build artifacts and commit conventions.

## License

MIT — see [`LICENSE`](LICENSE). As in Howl, there is an additional stipulation: if you
distribute this app or a part of it, you may not use the name "REnard" (or a very similar
name) without permission.

Third-party licenses: bleak (MIT), DGLAB-controller-python (MIT), Jedi (MIT),
Pygments (BSD-2-Clause), numpy (BSD-3-Clause), Python and Tk (PSF), winrt-* (BSD-3-Clause).
