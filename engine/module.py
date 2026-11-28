"""Скриптовые модули: класс, который приложение поллит через tick.

Модуль никогда не пишет в BLE напрямую — он получает `app` и трогает устройства
через него. Все колбэки вызываются в Tk-потоке: tick — по таймеру, события —
из «насоса» очереди (см. engine.pump_module_events).
"""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from typing import Any, Callable, Optional

from . import hwl, sandbox
from .paths import project_root
from .waveform import Waveform


class Module:
    """Базовый класс модуля. Переопределяйте только нужное."""

    def init(self, app: "ModuleApp") -> None:
        """Один раз при загрузке. Здесь можно создать окно."""

    def tick(self, app: "ModuleApp", dt_ms: float) -> None:
        """~20 раз в секунду. Быстро: без sleep, IO и сети."""

    def on_button(self, app: "ModuleApp", key: str, pressed: bool) -> None:
        """Нажатие/отпускание кнопки PawPrint (только на переходах)."""

    def on_frame(self, app: "ModuleApp", key: str, frame: Any) -> None:
        """Каждый D0-кадр (~100 мс): цвет, ускорение, углы, напряжение."""

    def on_event(self, app: "ModuleApp", key: str, event: Any) -> None:
        """События 0x5A/0x5B/0x5C (activate / deactivate / param_change)."""

    def on_wheel(self, app: "ModuleApp", a: int, b: int) -> None:
        """Физическое колесо Coyote (B1 с seq = 0)."""

    def on_intensity(self, app: "ModuleApp", a: int, b: int) -> None:
        """Любое изменение фактической интенсивности из B1."""

    def shutdown(self, app: "ModuleApp") -> None:
        """Остановка: закрыть окна, погасить свет, освободить ресурсы."""


class ModuleApp:
    """То, что видит модуль. Прямого доступа к BLE-клиенту нет."""

    def __init__(self, engine) -> None:
        self._engine = engine
        self.windows: list = []
        self._timers: dict[int, object] = {}
        self._next_timer = 1
        self._closed = False

    # ------------------------------------------------------------ устройства
    def pawprint(self, key: str):
        return self._engine.get_pawprint(key)

    def pawprints(self) -> list[str]:
        return sorted(self._engine.pawprints)

    @property
    def coyote(self):
        return self._engine.coyote

    # ---------------------------------------------------------------- сервис
    def log(self, message: str) -> None:
        self._engine.log(f"[module] {message}")

    # ----------------------------------------------------------------- волны
    def play_ambient(self, source=None, channel: str = "A", loop: bool = True) -> None:
        """Постоянная волна канала (путь .json или Waveform). `source=None` — снять."""
        coyote = self._engine.coyote
        if coyote is not None:
            coyote.play_ambient(_as_waveform(source), channel, loop)

    def play_temp(
        self, source=None, channel: str = "A", intensity_delta: int = 0
    ) -> None:
        """Временная волна: один раз, потом возвращается ambient.

        `intensity_delta` — на сколько изменить интенсивность канала на время волны.
        `source=None` — снять временную волну (и вернуть интенсивность).
        """
        coyote = self._engine.coyote
        if coyote is not None:
            coyote.play_temp(_as_waveform(source), channel, intensity_delta)

    def is_ambient_playing(self, channel: str = "A") -> bool:
        coyote = self._engine.coyote
        return bool(coyote is not None and coyote.is_ambient_playing(channel))

    def is_temp_playing(self, channel: str = "A") -> bool:
        coyote = self._engine.coyote
        return bool(coyote is not None and coyote.is_temp_playing(channel))

    def stop_pulses(self) -> None:
        coyote = self._engine.coyote
        if coyote is not None:
            coyote.stop_pulses()

    # ----------------------------------------------------------- живые кадры
    def append_waveform(self, freqs, ints, channel: str = "A") -> bool:
        """Добавить кадр (4 частоты + 4 интенсивности) в живую очередь канала.

        Кадр = одно окно 100 мс. Цикл B0 забирает по кадру; когда очередь пуста,
        играет ambient (если задан), иначе тишина.

        Возвращает False, если Coyote не подключён — кадр никуда не попал.
        """
        coyote = self._engine.coyote
        if coyote is None:
            return False
        coyote.append_waveform(freqs, ints, channel)
        return True

    def append_waveforms(self, frames, channel: str = "A") -> bool:
        """Добавить несколько кадров: [(freqs, ints), ...]. False — нет устройства."""
        coyote = self._engine.coyote
        if coyote is None:
            return False
        coyote.append_waveforms(frames, channel)
        return True

    def pending_frames(self, channel: str = "A") -> int:
        """Сколько кадров ещё не проиграно (чтобы модуль сам держал темп)."""
        coyote = self._engine.coyote
        return coyote.pending_frames(channel) if coyote is not None else 0

    def frequency_color(self, freq: int) -> str:
        """Цвет для частоты (10 — красный, 240 — зелёный): для своей графики в окне."""
        with sandbox.trusted():
            from ui.main_window import frequency_color

            return frequency_color(int(freq))

    def reset_trigger(self, key: str) -> None:
        """Сбросить параметр триггера PawPrint (команда 0x5F).

        Активные состояния не снимает — только обнуляет параметр, который накопили
        триггеры (кнопка/ускорение/угол). Режим триггера не меняет.
        """
        device = self._engine.get_pawprint(key)
        if device is not None:
            device.reset_param()

    def clear_waveform(self, channel: str = "A") -> None:
        coyote = self._engine.coyote
        if coyote is not None:
            coyote.clear_waveform(channel)

    # ---------------------------------------------------------------- HWL files
    def hwl_files(self) -> list[Path]:
        """HWL files of the bundled library (or of the project root as a fallback).

        Scans ``HWL (v2 Yin)`` recursively; when that folder is missing the whole
        project root is scanned. Module code has no filesystem access, so this is
        the supported way to fill a file board.
        """
        with sandbox.trusted():
            folder = ROOT / HWL_FOLDER
            if not folder.is_dir():
                folder = ROOT
            return hwl.scan(folder)

    def load_hwl(self, path):
        """Load an HWL file for the module; ``None`` when it is missing or invalid.

        A relative path is resolved against the project root (like `_as_waveform`).
        """
        with sandbox.trusted():
            file = _project_path(path)
            try:
                return hwl.load(file)
            except (OSError, ValueError) as error:
                self.log(f"hwl: {error}")
                return None

    def hwl_frame(self, data, index: int, side: str = "left", *, amp_scale: float = 1.0):
        """One 100 ms frame of an HWL file (a path or a loaded ``Hwl``).

        HWL files are stereo; ``side`` picks the left (``left_amp/left_freq``)
        or the right (``right_amp/right_freq``) half. Uses exactly the same
        mapping as ``engine.hwl.to_waveform``; the last frame is padded with
        silence when the pulse count is not a multiple of 4.
        """
        if data is None:
            return None
        if not isinstance(data, hwl.Hwl):
            data = self.load_hwl(data)
        if data is None or index < 0 or index >= data.frame_count:
            return None
        return hwl.frame_values(data, index, side, amp_scale=amp_scale)

    def hwl_tree(self, folder=None) -> list[dict]:
        """Nested ``.hwl`` file tree for the file-tree widget.

        Scans ``folder`` (default: the bundled ``HWL (v2 Yin)`` library, falling
        back to the project root) and groups the files by their directory
        segments relative to the scan root. Every node is a dict::

            {"name": str, "path": str, "is_dir": bool, "children": [...]}

        Files have no ``children`` key. Siblings are sorted directories first,
        then case-insensitively by name. Module code has no filesystem access,
        so this is the supported way to feed ``win.file_tree(...)``.
        """
        with sandbox.trusted():
            if folder is None:
                root = ROOT / HWL_FOLDER
                if not root.is_dir():
                    root = ROOT
            else:
                root = _project_path(folder)
            if not root.is_dir():
                return []
            files = hwl.scan(root)

            tree: list[dict] = []
            directories: dict[tuple[str, ...], dict] = {}
            for file in files:
                try:
                    parts = file.relative_to(root).parts
                except ValueError:  # pragma: no cover - scan() always stays under root
                    parts = (file.name,)
                if not parts:
                    continue
                container = tree
                key: tuple[str, ...] = ()
                for segment in parts[:-1]:
                    key += (segment,)
                    node = directories.get(key)
                    if node is None:
                        node = {
                            "name": segment,
                            "path": str(root.joinpath(*key)),
                            "is_dir": True,
                            "children": [],
                        }
                        directories[key] = node
                        container.append(node)
                    container = node["children"]
                container.append(
                    {"name": parts[-1], "path": str(file), "is_dir": False}
                )

        def sort_nodes(nodes: list[dict]) -> None:
            nodes.sort(
                key=lambda node: (
                    0 if node.get("is_dir") else 1,
                    str(node.get("name", "")).lower(),
                    str(node.get("name", "")),
                )
            )
            for node in nodes:
                if node.get("is_dir"):
                    sort_nodes(node.get("children") or [])

        sort_nodes(tree)
        return tree

    def play_hwl(
        self,
        path,
        loop: bool = True,
        amp_scale: float = 1.0,
        both: bool = True,
        channel: str = "A",
    ) -> bool:
        """Play an HWL file as ambient waves, stereo by default.

        HWL is stereo: with ``both=True`` the file is loaded once and its left
        side plays on channel A while its right side plays on channel B. With
        ``both=False`` only the left side plays on ``channel`` (default A),
        which keeps the old single-channel behaviour; ``channel`` is ignored
        when ``both=True`` because the stereo pair is always A/B.

        Returns ``False`` when the file is missing/invalid or no Coyote is
        connected, so a module can react instead of silently doing nothing.
        """
        if self._engine.coyote is None:
            return False
        data = self.load_hwl(path)
        if data is None:
            return False
        try:
            left = hwl.to_waveform(data, "left", amp_scale=amp_scale, loop=loop)
            right = (
                hwl.to_waveform(data, "right", amp_scale=amp_scale, loop=loop)
                if both
                else None
            )
        except ValueError as error:
            self.log(f"play_hwl: {error}")
            return False
        if both:
            self.play_ambient(left, "A", loop)
            self.play_ambient(right, "B", loop)
        else:
            self.play_ambient(left, channel, loop)
        return True

    # -------------------------------------------------------------- таймеры
    def after(self, delay_ms: int, callback: Callable[[], None]) -> int:
        """Однократный вызов через задержку. Возвращает id таймера."""
        return self._schedule_timer(delay_ms, callback, repeat=False)

    def every(self, interval_ms: int, callback: Callable[[], None]) -> int:
        """Повторяющийся вызов каждые interval_ms."""
        return self._schedule_timer(interval_ms, callback, repeat=True)

    def cancel(self, timer_id: int) -> None:
        future = self._timers.pop(timer_id, None)
        if future is not None:
            try:
                future.cancel()
            except Exception:  # noqa: BLE001
                pass

    def cancel_timers(self) -> None:
        """Снять все таймеры модуля (вызывается при остановке сессии)."""
        self._closed = True
        for timer_id in list(self._timers):
            self.cancel(timer_id)
        self._timers.clear()

    def _schedule_timer(self, delay_ms: int, callback, repeat: bool) -> int:
        if self._closed:
            return 0
        loop = getattr(self._engine, "_loop", None)
        if loop is None:
            return 0
        timer_id = self._next_timer
        self._next_timer += 1
        future = asyncio.run_coroutine_threadsafe(
            self._timer_loop(delay_ms, callback, repeat), loop
        )
        self._timers[timer_id] = future
        return timer_id

    async def _timer_loop(self, delay_ms: int, callback, repeat: bool) -> None:
        delay = max(0.0, delay_ms / 1000.0)
        while not self._closed:
            await asyncio.sleep(delay)
            if self._closed:
                return
            post = getattr(self._engine, "post_module_event", None)
            if post is not None:
                post(("timer", self, callback))
            if not repeat:
                return

    # -------------------------------------------------------------- окно модуля
    def window(self, title: str = "Модуль", size: tuple[int, int] = (360, 360)):
        """Отдельное окно модуля. Создавать в `init` (это Tk-поток)."""
        # Импорт виджетов — код приложения, а не модуля: выполняем вне песочницы,
        # иначе аудит-хук запретит импорт ui.module_ui.
        with sandbox.trusted():
            from ui.module_ui import ModuleWindow

            window = ModuleWindow(
                self._engine,
                title=title,
                size=size,
                on_stop_session=self._stop_session,
            )
        self.windows.append(window)
        return window

    def close_windows(self) -> None:
        """Close every module window without stopping the session again.

        ``ModuleHost.stop`` calls this while the session is already being torn
        down, so each window is marked first: its close callback then must not
        ask the engine to stop the session (that would recurse).
        """
        for window in list(self.windows):
            try:
                window._closing_from_session = True
            except Exception:  # noqa: BLE001 - a stand-in window may be read-only
                pass
            try:
                window.close()
            except Exception:  # noqa: BLE001
                pass
        self.windows.clear()

    def _stop_session(self) -> None:
        """Ask the engine to stop this user module session (window close path)."""
        stop = getattr(self._engine, "stop_user_module", None)
        if stop is None:
            stop = getattr(self._engine, "_stop_module", None)
        if stop is not None:
            stop()


ROOT = project_root()
HWL_FOLDER = "HWL (v2 Yin)"


def _project_path(path) -> Path:
    """Resolve a module-supplied path against the project root."""
    file = Path(path)
    if not file.is_absolute():
        file = ROOT / file
    return file


def _as_waveform(source) -> Optional[Waveform]:
    """Принимаем путь (относительно корня проекта) или готовую Waveform."""
    if source is None:
        return None
    if isinstance(source, Waveform):
        return source
    path = Path(source)
    if not path.is_absolute():
        path = ROOT / path
    return Waveform.load(path)


class ModuleHost:
    """Загружает файл модуля, держит его состояние и раздаёт события."""

    MAX_ERRORS = 10

    def __init__(self, engine, path: str) -> None:
        self.engine = engine
        self.path = path
        self.app = ModuleApp(engine)
        self.module: Optional[Module] = None
        self.errors = 0
        self.disabled = False
        self._buttons: dict[str, bool] = {}

    # ------------------------------------------------------------- lifecycle
    def start(self) -> None:
        module = self._load()
        self.module = module
        self._call(module.init, self.app)

    def stop(self) -> None:
        module = self.module
        self.module = None
        if module is not None:
            self._call(module.shutdown, self.app)
        self.app.cancel_timers()
        self.app.close_windows()

    def tick(self, dt_ms: float) -> None:
        module = self.module
        if module is not None and not self.disabled:
            self._call(module.tick, self.app, dt_ms)

    # --------------------------------------------------------------- события
    def dispatch(self, event: tuple) -> None:
        module = self.module
        if module is None or self.disabled:
            return

        kind = event[0]
        if kind == "frame":
            _, key, frame = event
            self._call(module.on_frame, self.app, key, frame)
            pressed = bool(frame.button_pressed)
            if self._buttons.get(key) != pressed:
                self._buttons[key] = pressed
                self._call(module.on_button, self.app, key, pressed)
        elif kind == "event":
            _, key, device_event = event
            self._call(module.on_event, self.app, key, device_event)
        elif kind == "wheel":
            _, a, b = event
            self._call(module.on_wheel, self.app, a, b)
        elif kind == "intensity":
            _, a, b = event
            self._call(module.on_intensity, self.app, a, b)
        elif kind == "timer":
            _, app, callback = event
            if app is self.app:
                self._call(callback)

    # ---------------------------------------------------------------- загрузка
    def _load(self) -> Module:
        path = Path(self.path)
        if not path.is_file():
            raise FileNotFoundError(f"module not found: {path}")
        source = path.read_text(encoding="utf-8")
        try:
            namespace = sandbox.build_namespace(path, source)
        except sandbox.SandboxError as error:
            self.engine.log(f"[module] sandbox: {error}")
            raise
        return sandbox.find_module(namespace, path)

    # ---------------------------------------------------------------- ошибки
    def _call(self, func, *args) -> None:
        if self.disabled:
            return
        try:
            with sandbox.active():
                func(*args)
        except Exception as error:  # noqa: BLE001 - модуль не должен ронять приложение
            self.errors += 1
            name = getattr(func, "__name__", repr(func))
            self.engine.log(f"[module] error in {name}: {error!r} (total {self.errors})")
            if self.errors >= self.MAX_ERRORS:
                self.disabled = True
                self.engine.log("[module] too many errors, module disabled")
