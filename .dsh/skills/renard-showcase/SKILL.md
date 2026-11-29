---
name: renard-showcase
description: Use when adding or changing a showcase module, UI widget, engine feature, waveform or HWL feature in the REnard project (F:\estim, GitHub Zetroks/REnard) — covers sandbox-safe imports, English UI, tests, docs, README, build artifacts and commit conventions.
---

# REnard: adding a showcase or feature

REnard is a Windows tkinter app for DG-LAB Coyote 3.0 + PawPrint. A "showcase" is a
module in `user_logic/` (plus, when needed, a reusable widget in `ui/module_ui.py`)
that demonstrates one feature and is covered by a smoke test. Follow this checklist
end to end; do not stop at "it runs on my machine".

## 1. Decide the layer

| What you add | Where it goes |
|---|---|
| Pure logic, parsing, math | `engine/<name>.py` |
| App capability for modules (files, devices, frames) | `engine/module.py` (`ModuleApp`) |
| Reusable visual control | `ui/module_ui.py` (`ModuleFactories` + widget class) |
| Showcase itself | `user_logic/<name>_demo.py` (`<Name>Demo(Module)`) — a module is just a file; no registration needed |
| Docs | `docs/<topic>.md` + `docs/README.md` index + `docs/module_api.md` / `docs/ui.md` |

## 2. Sandbox rules (the usual trap)

Modules run under `engine/sandbox.py`:

- **allowed** imports: `math, cmath, random, json, re, time, statistics, itertools, functools, collections, dataclasses, typing, enum, string, numbers, decimal, fractions, operator, heapq, bisect, numpy`, plus `from engine import Module, Frame, Waveform, WaveFrame, FrameQueue, LedColor, Vec2, Vec3, clamp, lerp, lerp_clamped, inverse_lerp, map_range, smoothstep`.
- **not allowed**: `pathlib`, `os`, `sys`, `tkinter`, `import engine`, `from ui...`, `getattr`, `open`, `eval`, `type`, f-string introspection, `.format` on strings.
- Therefore: any filesystem/UI operation the showcase needs must be a method on `ModuleApp`
  (e.g. `app.hwl_tree()`, `app.load_hwl()`, `app.play_hwl()`), and any new visual control must
  live in `ui/module_ui.py` and be exposed as a factory (`win.my_widget(...)`).
- Callbacks passed to widgets are wrapped by `sandbox.guard`; timers and events already run
  sandboxed through `ModuleHost._call`.
- Never use an unbounded `while` in `tick`; `append_waveform` returns `False` when no Coyote is
  connected and `pending_frames()` stays `0` — a `while pending < N` loop freezes the UI.

## 3. Writing the showcase

- English UI, sentence case, short labels. No Cyrillic anywhere in `ui/`, `engine/` runtime
  strings, `user_logic/`, docs or README.
- Module skeleton: `init(app)` (create window/widgets, `app.every(...)`), `tick(app, dt_ms)`,
  optional `on_button/on_frame/on_event/on_wheel/on_intensity`, `shutdown(app)`.
- Window: `app.window("Title", (w, h))`, `win.layout("column"|"grid"|"row")`,
  `win.add_row(widget, weight=0|1)` so headers stay compact and lists/trees expand.
- Pacing: frames are 100 ms; keep `pending_frames(channel) < 3` so latency stays low.
- Both channels are independent — a stereo source (HWL) feeds left→A, right→B.
- Reading devices: `app.coyote`, `app.pawprint(key)`, `app.pawprints()`, `app.get_pawprint(key)`.
- Emitting: `app.append_waveform(freqs4, ints4, channel)`, `app.play_ambient/play_temp`,
  `app.play_hwl`, `coyote.set_strength`, `pawprint.set_led/set_led_blink`.

## 4. Verify (mandatory before committing)

```bat
python -c "import main"
python tools\smoke_<name>.py          :: new test for the showcase
python tools\smoke_module_ui.py       :: widget factories still fine
python tools\smoke_sandbox.py         :: every user_logic/*.py loads in the sandbox
python tools\smoke_hwl.py             :: if files/transfer are touched
python tools\smoke_mathx.py           :: if math helpers are touched
```

- The new test must use the existing style: `check(name, condition, detail)` helper, a
  `main()` returning 0/1, final line `OK: все проверки прошли` (or English equivalent) and
  `SystemExit(main())`.
- Cover: happy path, empty/missing input, "no Coyote" path, and the UI interaction
  (`event_generate` on canvases/buttons where practical).
- Add the showcase to `docs/sandbox.md`'s module list check (automatic) and to the CI test
  list in `.github/workflows/build.yml` only if you want CI to run it (all smoke tests are
  already listed; add the new file if the name is new).

## 5. Documentation

- `docs/<topic>.md`: what the feature is, quick reference table, formula/mapping, example,
  `## See also` links.
- `docs/module_api.md`: new `app.*` method or widget factory (signature + one line).
- `docs/ui.md`: new widget row in the capabilities table; move the item out of
  "Ideas / not implemented yet" if it was listed there.
- `README.md`: one bullet under `## Features` and, if the showcase is notable, a row in the
  screenshots table (image in `docs/images/`).
- `docs/README.md`: index table entry when a new document is added.

## 6. Build and commit

```bat
python tools\build_portable.py        :: dist/estim-portable (sources + venv + _vendor)
tools\build_exe.bat                   :: dist/estim/estim.exe (PyInstaller onedir, icon, no console)
```

- Do not commit `dist/`, `_vendor/`, `.venv/`, `build/`, `device_state.json`, `*.hwl` libraries
  (see `.gitignore`).
- Commit message: imperative English subject, e.g.
  `Add HWL player showcase` / `Stereo HWL playback and file-tree showcase`; mention the
  showcase name and the user-visible change.
- `git status` must be clean after the commit; push to `origin main` (repo `Zetroks/REnard`).

## 7. Known environment quirks

- Shell writes to `F:\estim\engine`, `F:\estim\ui`, `F:\estim\user_logic` are often denied by the
  sandbox — use the edit/write tools for those paths.
- `numpy` is vendored in `_vendor/` and listed in `requirements.txt`; the app also runs without
  it, `engine.Frame` then raises a clear error.
- HWL library folder is `HWL (v2 Yin)` next to `main.py`/`estim.exe`; `app.hwl_tree()` falls back
  to the project root when it is missing.
- Closing a module window stops the module session; opening the simulator window starts the
  simulator, closing it stops the simulator and the module.
