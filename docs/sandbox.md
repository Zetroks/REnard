# Module sandbox

Modules are written by users, so the code that runs is untrusted by default. The goal
of the sandbox is that **a module cannot do anything dangerous to the system** — files,
processes, network, registry — while it keeps working with devices, waves, windows and
numpy.

## Overview

Protection consists of four layers: an import allowlist, stripped builtins, AST checks
before execution and a runtime audit hook (PEP 578). The audit hook is only active while
module code is running (thread-local), so the normal application and the BLE thread are
unaffected. Callbacks of module widgets are wrapped in `sandbox.guard`, and timers and
events arrive through `ModuleHost._call` — all of that also runs inside the sandbox.

## Quick reference

| Question | Answer |
|---|---|
| What may a module import? | `math`, `cmath`, `random`, `json`, `re`, `time`, `statistics`, `itertools`, `functools`, `collections`, `dataclasses`, `typing`, `enum`, `string`, `numbers`, `decimal`, `fractions`, `operator`, `heapq`, `bisect`, `numpy`; from `engine` only `Module`, `Frame`, `Waveform`, `WaveFrame`, `FrameQueue`, `LedColor`, `Vec2`, `Vec3`, `clamp`, `lerp`, `lerp_clamped`, `inverse_lerp`, `map_range`, `smoothstep` |
| What is blocked before the code runs? | imports outside the list, dangerous builtins, dunder attributes, `.format`/`.format_map`, numpy file helpers |
| What is blocked while the code runs? | `os.*`, `subprocess.*`, `socket.*`, `ctypes.*`, `shutil.*`, `pickle.*`, `winreg.*`, `msvcrt.*`, `resource.*`, `pty.*`, `fcntl.*`, `sys.settrace/setprofile/_getframe/addaudithook`, `_thread.start_new_thread`, file writes, imports outside the list |
| What kind of isolation is it? | in-process, thread-local; **not** a hard security boundary |

## 1. What a module may do

- `from engine import Module, Frame, Waveform, WaveFrame, FrameQueue, LedColor`;
- `from engine import Vec2, Vec3, clamp, lerp, lerp_clamped, inverse_lerp,
  map_range, smoothstep` for coordinate and value math;
- `import math, cmath, random, json, re, time, statistics, itertools, functools,
  collections, dataclasses, typing, enum, string, numbers, decimal, fractions,
  operator, heapq, bisect, numpy`;
- create windows through `app.window(...)` (touchpad, buttons, fields, sliders, bars,
  groups, a `canvas`) and draw on the canvas;
- play waves, generate frames (`append_waveform`), control PawPrint lights;
- print to the **Log** panel (`print` goes there).

## 2. Defence layers

| Layer | What it does |
|---|---|
| **Import allowlist** | anything outside the list raises `SandboxError`; `engine` is replaced by a proxy exposing only the safe names; submodules of `numpy` and `engine` are forbidden |
| **Stripped builtins** | no `open`, `eval`, `exec`, `compile`, `__import__`, `getattr`, `setattr`, `delattr`, `vars`, `globals`, `locals`, `dir`, `type`, `input`, `breakpoint`, `memoryview`, `help`, `exit` |
| **AST check** | before execution: dunder attributes are forbidden (`__class__`, `__subclasses__`, `__globals__`, `__dict__`, `__mro__`, ...), as are `.format`/`.format_map` (they walk attributes through a string) and `numpy.load/save/loadtxt/...` |
| **Audit hook (PEP 578)** | while the module runs: `os.*`, `subprocess.*`, `socket.*`, `ctypes.*`, `shutil.*`, `pickle.*`, `winreg.*`, `msvcrt.*`, `resource.*`, `pty.*`, `fcntl.*`, `sys.settrace/setprofile/_getframe/addaudithook`, `_thread.start_new_thread`; file writes; imports outside the allowlist |

Callbacks of module widgets are wrapped in `sandbox.guard`, and timers and events arrive
through `ModuleHost._call` — all of that runs inside the sandbox too.

## 3. Attack catalogue

| Attack | Example | Layer |
|---|---|---|
| Spawn a process | `import subprocess; subprocess.run("calc")` | import + audit |
| System call | `import os; os.system("calc")` | import + audit |
| Files | `open(r"C:\Windows\win.ini")` | builtins (no `open`) |
| Write a file | `import numpy as np; np.save("x", data)` | AST + audit |
| Read a file | `import pathlib; pathlib.Path("...").read_text()` | import |
| Network | `import socket; socket.create_connection(...)` | import + audit |
| DLL / memory | `import ctypes; ctypes.windll.kernel32...` | import + audit |
| Registry | `import winreg` | import + audit |
| Deserialization bomb | `import pickle; pickle.loads(...)` | import + audit |
| Escape through objects | `(1).__class__.__subclasses__()` | AST (dunder) |
| Escape through `format` | `"{0.__class__}".format(obj)` | AST (`.format`) |
| Dynamic import | `__import__("os")` | builtins + AST |
| Introspection | `getattr(app, "_engine")` | builtins (no `getattr`) |
| Hidden engine export | `from engine import Engine` | AST + proxy |
| Write to the engine log file | `engine...` | unavailable through the proxy |
| Escape through a thread | `threading` / `_thread` | import + audit |

The checks live in `tools/smoke_sandbox.py`, together with the allowed scenarios (math,
random, numpy, `print`) and a load check of every example module, so that normal modules are
not broken.

## 4. Limits and residual risks (important)

This is isolation **inside one process**. It closes the channels listed above, but it is
not absolute:

1. `app._engine` is formally reachable (`app.__dict__` is not, but the attribute is
   visible). Through it a module cannot escape into the system — only control the
   application.
2. File **reads** are allowed (only writes are forbidden): a module can read `waves/*.json`
   and any file it can reach through the permitted APIs. There is nowhere to leak data to —
   the network is closed — but file privacy is not guaranteed.
3. C extensions (`numpy`) run natively: their bugs and vulnerabilities are outside the
   sandbox's control. numpy's file functions are closed separately.
4. `time.sleep` in `tick` hangs the UI (the watchdog only writes to the log).
5. Memory and CPU are not limited: an infinite loop or a large allocation will hang the
   application.

## 5. Roadmap: real isolation (a separate process)

The next step, if the guarantee "nothing is possible" is required:

1. **A separate process** `estim-module.exe` with the same Python; the module talks to the
   application over JSON-RPC through a pipe.
2. **A broker**: allowed calls (`append_waveform`, `play_ambient`, `set_led`, `window.*`)
   execute in the main process; the child gets neither a BLE client nor file paths.
3. **Windows restrictions**: a job object (memory, CPU and process-count limits), a
   restricted token / AppContainer (no file or network access), no child processes.
4. **Module windows**: the child creates its own Tk window; the application only sends
   commands (open/close/update values).
5. **A call timeout**: a hung module is killed through the job object and the UI is not
   affected.

Until that step, the current sandbox is "strict discipline" rather than a security boundary
against a targeted attack: it stops the whole catalogue above, and any code written
carelessly.

## See also

- [Module API](module_api.md) — what a module is actually allowed to call.
- [Scripting layer](scripting.md) — the module session and event model.
- [Waves and sensation](waves.md) — the wave JSON files a module may read.
- [Documentation index](README.md) — all documents by topic.
