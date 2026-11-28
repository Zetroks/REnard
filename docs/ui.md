# Module UI

Everything a session module can put on screen today. The entry point is
`win = app.window(title, size)` from `Module.init` (all calls happen in the Tk
thread); every widget below is dark-themed and created through `win` or through
a group/scroll container inside it. The API reference is
[Module API](module_api.md#5-module-window).

| Capability | API | What it does |
|---|---|---|
| Window | `app.window(title, size=(360, 360))` | Separate module window; the title-bar close stops the module session. |
| Layout | `win.layout("grid" \| "column" \| "row" \| "free")` | Automatic square grid (default), single column, single row, or manual placement. |
| Manual placement | `win.free(widget, x, y, w, h)` | Pin a widget inside the window using 0..1 fractions of its size. |
| Row weights | `win.add_row(widget, weight=1)` | Column layout with a compact header (`weight=0`) and a stretching body (`weight=1`). |
| Group | `win.group(caption="", layout="column", compact=False)` | Bordered frame that is one cell of the parent layout and has the same widget factories inside. |
| Label | `win.label(text, muted=False)` | Static text row; `muted=True` uses the dim caption colour. |
| Button | `win.button(text, on_click=..., on_press=..., on_release=..., width=..., compact=False)` | Push button with click plus optional press/release callbacks. |
| LCD field | `win.field(caption, value, minimum, maximum, step, on_change)` | Integer counter with a seven-segment display and up/down steps; `win.lcd` is an alias. |
| Slider | `win.slider(caption, value, minimum, maximum, step, decimals, on_change)` | Continuous slider with rounded steps, a live number and mouse-wheel support. |
| Bar | `win.bar(caption, value, maximum)` | Read-only horizontal level strip drawn on a canvas; `set(value)` / `get()`. |
| Pills | `win.pill(caption, options, value, on_change)` | One-of-N segmented choice with `●` / `○` markers; `get()` / `set(option)`. |
| Touchpad | `win.touchpad(caption, on_enter, on_leave, on_touch, on_release, width, height)` | 2D pad that reports the pointer position in 0..1 fractions. |
| Canvas | `win.canvas(height=70)` | Empty dark `tk.Canvas` for custom drawing (lines, shapes, text, Tk images). |
| PawPrint picker | `win.paw_selector(caption, on_change)` | Row of device colour chips; `get()` / `set(key)` pick one connected PawPrint. |
| PawPrint calibrator | `win.paw_calibrator(caption, on_change)` | Record min/max angles for two positions and read a signed distance from each box. |
| 3D hull calibrator | `win.paw_hull_calibrator(caption, on_change)` | Record 3D angle clouds, draw convex hulls per device and report the signed hull distance. |
| Progress / seek | `win.progress(length=400, maximum=100, on_seek=..., on_seek_done=...)` | Determinate progress bar that can be clicked and dragged to seek; reports 0..1. |
| Scroll container | `win.scroll(height=280)` | Vertically scrolling column; the usual widget factories work inside it. |
| File tree | `win.file_tree(tree, on_file=...)` | Collapsible directory tree over `app.hwl_tree()` data; scrolls, mouse wheel included. |
| Timers | `app.after(ms, callback)`, `app.every(ms, callback)`, `app.cancel(id)` | One-shot and repeating callbacks in the Tk thread; cancelled when the session stops. |
| Lifecycle | `win.on_close(callback)`, `win.close()`, `win.closed` | Close hooks and a programmatic close; a user close stops the module session. |

## Notes

- Widgets that report a value keep it: `get()` returns the current value and
  `set(value, notify=False)` updates it without firing `on_change` unless
  `notify=True`.
- Callbacks are wrapped by the sandbox, so a module callback runs under the same
  restrictions as the rest of the module.
- `win.canvas(...)` returns a plain `tk.Canvas`; no `tkinter` import is needed in
  module code, and `engine.Vec2` / `engine.map_range` help with coordinates.
- Closing any module window stops the session: all module windows close, timers
  are cancelled and `shutdown(app)` runs once.

## Ideas / not implemented yet

- Plot and graph widgets (line charts, spectrograms) — only the hull calibrator
  draws a graph today.
- Tabs / notebook containers.
- Text input (`Entry`, `Text`) and keyboard shortcuts/focus handling.
- Images (module-owned `PhotoImage`/PNG) and animated icons.
- Drag-and-drop between widgets.
- Tables and list boxes.
- Menus, tooltips and modal dialogs.
- Horizontal scrolling and scrolling arbitrary nested layouts (the scroll
  container scrolls one column; the file tree has its own viewport).
- Colour pickers (device colour chips are fixed).
- Helpers to enable/disable a whole group at once.
