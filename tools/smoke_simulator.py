"""Проверка симулятора: виртуальные Coyote/PawPrint и окно управления.

Запуск:  python tools/smoke_simulator.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

from engine import Engine, Waveform  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


def main() -> int:
    print("1) Включение симулятора")
    engine = Engine()
    engine.enable_simulator(2)
    check("coyote подключён", engine.coyote is not None and engine.coyote.connected)
    check("два pawprint", len(engine.pawprints) == 2, str(list(engine.pawprints)))
    check("все подключены", all(dev.connected for dev in engine.pawprints.values()))
    check("флаг включён", engine.simulator_active is True)

    print("2) Интенсивность и волны")
    engine.set_coyote_strength("A", 25)
    check("интенсивность A = 25", engine.coyote.intensity_a == 25, str(engine.coyote.intensity_a))
    engine.coyote.play_ambient(Waveform.constant([10] * 4, [50] * 4), "A")
    time.sleep(0.35)
    check("кадры идут", engine.coyote.pulse_seq >= 2, str(engine.coyote.pulse_seq))
    check(
        "в кадре 50",
        engine.coyote.last_pulse_a and engine.coyote.last_pulse_a[0] == (10, 50),
        str(engine.coyote.last_pulse_a[:1]),
    )
    check("streaming", engine.coyote.streaming is True)

    print("3) PawPrint генерирует кадры")
    paw = engine.get_pawprint("pawprint-1")
    time.sleep(0.25)
    check("кадры пришли", paw.frame_count >= 2, str(paw.frame_count))
    paw.button_pressed = True
    paw.acceleration = 120
    paw.angle_x = -10
    time.sleep(0.25)
    frame = paw.raw_frame
    check("кнопка нажата", frame.button_pressed is True)
    check("ускорение 120", frame.acceleration == 120, str(frame.acceleration))
    check("угол X -10", frame.angle_x == -10, str(frame.angle_x))

    print("4) События уходят в очередь модуля")
    engine._events.queue.clear()
    paw.color = 5
    time.sleep(0.2)
    events: list[tuple] = []
    while not engine._events.empty():
        events.append(engine._events.get_nowait())
    frames = [event for event in events if event[0] == "frame"]
    check("кадры в очереди", len(frames) >= 1, str(len(frames)))
    own = [event for event in frames if event[1] == "pawprint-1"]
    if own:
        check("цвет 5 в кадре", own[-1][2].color == 5, str(own[-1][2].color))
    else:
        check("цвет 5 в кадре", False, "нет кадров pawprint-1")

    print("5) Состояние не пишется в файл")
    engine.state_path = ROOT / ".tmp_sim_state.json"
    engine.state_path.unlink(missing_ok=True)
    engine._persist_devices()
    check("файл не создан", not engine.state_path.exists())
    engine.state_path.unlink(missing_ok=True)

    print("5b) Сброс триггера")
    before = len(paw.events)
    paw.reset_param()
    check("событие сброса", len(paw.events) == before + 1, str(len(paw.events)))
    check("вид события", paw.events[-1].kind == "reset", paw.events[-1].kind)

    print("6) Выключение")
    engine.disable_simulator()
    check("coyote убран", engine.coyote is None)
    check("pawprints убраны", not engine.pawprints, str(list(engine.pawprints)))
    check("флаг снят", engine.simulator_active is False)

    print("7) Окно симулятора включает симуляцию при открытии")
    import tkinter as tk

    from ui.main_window import apply_dark_theme
    from ui.simulator_window import SimulatorWindow

    root = tk.Tk()
    root.withdraw()
    apply_dark_theme(root)
    window = None
    try:
        check("до открытия выключено", engine.simulator_active is False)
        window = SimulatorWindow(root, engine)
        window.withdraw()
        check("окно сразу включило симулятор", engine.simulator_active is True)
        check("блок Coyote собран", "_coyote" in window._paw_blocks)
        check("блоки pawprint собраны", "pawprint-1" in window._paw_blocks)

        window._set_intensity("A", 40)
        check("слайдер меняет интенсивность", engine.coyote.intensity_a == 40, str(engine.coyote.intensity_a))

        block = window._paw_blocks["pawprint-1"]
        window._toggle_button("pawprint-1")
        check("кнопка нажата", engine.get_pawprint("pawprint-1").button_pressed is True)
        check("подпись кнопки", "pressed" in block["button"].cget("text"), block["button"].cget("text"))

        window._set_color("pawprint-1", 3)
        check("цвет выставлен", engine.get_pawprint("pawprint-1").color == 3)

        window._gizmo("pawprint-1", SimpleNamespace(x=110, y=0))
        device = engine.get_pawprint("pawprint-1")
        check("гизмо: X вправо", device.angle_x == 127, str(device.angle_x))
        check("гизмо: Y вверх", device.angle_y == -127, str(device.angle_y))

        window._set_acceleration("pawprint-1", 200)
        check("ползунок ускорения", device.acceleration == 200, str(device.acceleration))

        block["accel"]["scale"].event_generate("<MouseWheel>", delta=-120)
        check("колесо: ускорение -1", device.acceleration == 199, str(device.acceleration))
        z_block = block["angle_z"]["scale"]
        z_block.event_generate("<MouseWheel>", delta=120)
        check("колесо: угол Z +1", device.angle_z == 1, str(device.angle_z))

        coyote_block = window._paw_blocks["_coyote"]["A"]["scale"]
        window._set_intensity("A", 40)
        coyote_block.event_generate("<MouseWheel>", delta=120)
        check("колесо: интенсивность +1", engine.coyote.intensity_a == 41, str(engine.coyote.intensity_a))
        coyote_block.event_generate("<MouseWheel>", delta=-240)
        check("колесо: интенсивность -2", engine.coyote.intensity_a == 39, str(engine.coyote.intensity_a))

        # External stop: the window notices on the next poll and closes itself.
        engine.disable_simulator()
        window._poll()
        check("внешний stop закрыл окно", window.closed and not window.winfo_exists())
        after_close_error = ""
        try:
            window._poll()
            window._draw_gizmo("pawprint-1")
            window._set_intensity("A", 10)
            window._toggle()
        except Exception as error:  # noqa: BLE001
            after_close_error = repr(error)
        check("poll/draw после закрытия безопасны", after_close_error == "", after_close_error)
    finally:
        try:
            if window is not None:
                window.destroy()
        except Exception:  # noqa: BLE001
            pass
        engine.stop()

    print("8) Закрытие окна останавливает симулятор и сессию модуля")
    module_engine = Engine()
    module_window = None
    close_window = None
    try:
        module_engine.start()
        module_engine.set_user_module(str(ROOT / "user_logic" / "ui_demo.py"))
        host = module_engine._module_host
        check("сессия модуля загружена", host is not None and host.module is not None)
        module_window = host.app.windows[0]
        module_window.withdraw()

        check("до окна симулятор выключен", module_engine.simulator_active is False)
        close_window = SimulatorWindow(root, module_engine)
        close_window.withdraw()
        check("окно включило симулятор", module_engine.simulator_active is True)
        check("модуль видит устройства", len(module_engine.pawprints) == 2, str(list(module_engine.pawprints)))

        close_window.close()
        check("окно закрыто", close_window.closed and not close_window.winfo_exists())
        check("симулятор выключен", module_engine.simulator_active is False)
        check("модуль остановлен", module_engine.module_name is None, str(module_engine.module_name))
        check("окно модуля закрыто", module_window.closed)
        after_close_error = ""
        try:
            close_window._poll()
            close_window._draw_gizmo("pawprint-1")
        except Exception as error:  # noqa: BLE001
            after_close_error = repr(error)
        check("после close нет TclError/AttributeError", after_close_error == "", after_close_error)
    finally:
        for widget in (module_window, close_window):
            try:
                if widget is not None:
                    widget.destroy()
            except Exception:  # noqa: BLE001
                pass
        try:
            module_engine.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            root.destroy()
        except Exception:  # noqa: BLE001
            pass

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
