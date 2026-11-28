from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import queue
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from .device import (
    CoyoteDevice,
    PawPrintDevice,
    DeviceDescriptor,
    COYOTE_NAME,
    PAWPRINT_NAME,
)  # noqa: F401  (re-exported via package)
from .module import ModuleHost
from .paths import project_root


def _int(value: object, default: int) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


class Engine:
    """Core orchestrator: device registry, coyote outputs, watches, lifecycle.

    Devices are created only when the user clicks "Connect" and bleak finds them,
    OR when saved devices are auto-connected after startup.
    """

    def __init__(self) -> None:
        self.coyote: CoyoteDevice | None = None
        self.pawprints: dict[str, PawPrintDevice] = {}
        self.started = False
        self.logs: list[str] = []
        self._watches: dict[str, Callable[[], Any]] = {}
        self._state_queue: "queue.Queue[bool]" = queue.Queue()
        self.scan_results: list[dict[str, Any]] = []
        self.user_module_path: str | None = None
        self.state_path: Path = project_root() / "device_state.json"

        self._saved_devices: list[DeviceDescriptor] = []
        self._coyote_config: dict[str, int] = {
            "soft_limit_a": 200,
            "soft_limit_b": 200,
            "freq_balance_a": 0,
            "freq_balance_b": 0,
            "int_balance_a": 0,
            "int_balance_b": 0,
        }
        self._reconnect_running = False

        # Pairing hint: logged once per app run, on the first empty scan.
        self._pairing_hint_shown = False

        # Симулятор: виртуальные устройства вместо железа.
        self.simulator_active = False
        self.sim_coyote = None
        self.sim_pawprints: dict[str, object] = {}

        # Очередь событий от устройств (пишется из asyncio-потока, читается в Tk).
        self._events: "queue.Queue[tuple]" = queue.Queue()
        self._module_host: Optional[ModuleHost] = None
        self._last_tick = time.monotonic()

        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._loop_thread.start()

    # ---------------------------------------------------------------- devices
    @property
    def connected_devices(self) -> list[tuple[str, object]]:
        """List of (key, device) for every currently connected device."""
        result: list[tuple[str, object]] = []
        if self.coyote is not None and self.coyote.connected:
            result.append(("coyote", self.coyote))
        for key, dev in sorted(self.pawprints.items()):
            if dev.connected:
                result.append((key, dev))
        return result

    def get_pawprint(self, name: str):
        return self.pawprints.get(name)

    # ------------------------------------------------------------------- logs
    def log(self, message: str) -> None:
        self.logs.append(message)
        print(message)

    def _log_pairing_hint(self) -> None:
        """Emit the pairing hint once per app run (first scan with no devices)."""
        if self._pairing_hint_shown:
            return
        self._pairing_hint_shown = True
        self.log(
            "pairing hint: hold the PawPrint button until its shoulder lights blink "
            "white/blue; hold both Coyote wheels down at the same time to enter pairing"
        )

    # ----------------------------------------------------------------- watches
    def watch(self, name: str, getter: Callable[[], Any]) -> None:
        self._watches[name] = getter

    def unwatch(self, name: str) -> None:
        self._watches.pop(name, None)

    def set_user_module(self, path: str | None) -> None:
        self.user_module_path = path

    def get_watch_value(self, name: str) -> Any:
        getter = self._watches.get(name)
        if getter is None:
            return None
        try:
            return getter()
        except Exception as error:  # noqa: BLE001
            return f"error: {error}"

    # ------------------------------------------------------- coyote -> outputs
    def set_coyote_strength(self, channel: str, value: int) -> None:
        if self.coyote is None:
            return
        self.coyote.set_strength(channel, value)
        self.notify_state()

    def set_coyote_soft_limit(self, channel: str, value: int) -> None:
        if self.coyote is None:
            return
        self.coyote.set_soft_limit(channel, value)
        self._persist_devices()
        self.notify_state()

    def set_coyote_balance(self, kind: str, channel: str, value: int) -> None:
        """kind: "freq" (параметр 1) или "int" (параметр 2)."""
        if self.coyote is None:
            return
        if kind == "freq":
            self.coyote.set_frequency_balance(channel, value)
        else:
            self.coyote.set_intensity_balance(channel, value)
        self._persist_devices()
        self.notify_state()

    def set_coyote_temp_intensity(self, channel: str, value: int, duration_ms: int) -> None:
        if self.coyote is None:
            return
        self.coyote.set_temp_intensity(channel, value, duration_ms)
        self.notify_state()

    def start_coyote_pulse(self, channel: str, freqs: list[int], ints: list[int]) -> None:
        if self.coyote is None:
            return
        self.coyote.start_pulse_stream(channel, freqs, ints)
        self.notify_state()

    def stop_coyote_pulse(self) -> None:
        if self.coyote is None:
            return
        self.coyote.stop_pulse_stream()
        self.notify_state()

    def disable_coyote_output(self) -> None:
        if self.coyote is None:
            return
        self.coyote.disable_output()
        self.notify_state()

    # ----------------------------------------------------------------- state
    def notify_state(self) -> None:
        self._state_queue.put(True)

    def _on_coyote_update(self) -> None:
        """B1 пришёл: обновляем UI и сообщаем модулю фактические интенсивности."""
        self.notify_state()
        coyote = self.coyote
        if coyote is not None:
            self._events.put(("intensity", coyote.intensity_a, coyote.intensity_b))

    def drain_state(self) -> bool:
        changed = False
        while True:
            try:
                self._state_queue.get_nowait()
                changed = True
            except queue.Empty:
                return changed

    # ----------------------------------------------------------------- saved devices
    def _state_paths(self) -> list[Path]:
        """Где искать и куда писать состояние: сначала рядом с программой, потом в профиль."""
        paths = [self.state_path]
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        fallback = Path(base) / "dg-lab-controller" / "device_state.json"
        if fallback != self.state_path:
            paths.append(fallback)
        return paths

    def _read_state(self) -> dict:
        """Читает состояние из первого доступного файла; переключается на рабочий."""
        for path in self._state_paths():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if path != self.state_path:
                self.log(f"state: using {path}")
                self.state_path = path
            return data if isinstance(data, dict) else {}
        return {}

    def _write_state(self, data: dict) -> None:
        """Атомарная запись; если папка недоступна — фолбэк в профиль пользователя."""
        text = json.dumps(data, ensure_ascii=False, indent=2)
        errors: list[str] = []
        for path in self._state_paths():
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                temporary = path.with_name(path.name + ".tmp")
                temporary.write_text(text, encoding="utf-8")
                os.replace(temporary, path)
            except OSError as error:
                errors.append(f"{path}: {error}")
                continue
            if path != self.state_path:
                self.log(f"state: saving to {path}")
                self.state_path = path
            return
        self.log("persist_devices failed: " + "; ".join(errors))

    def _load_saved_devices(self) -> None:
        data = self._read_state()
        saved: list[DeviceDescriptor] = []
        coyote_data = data.get("coyote") or {}
        if coyote_data.get("address"):
            saved.append(
                DeviceDescriptor(
                    kind="coyote",
                    address=str(coyote_data["address"]),
                    bluetooth_name=str(coyote_data.get("name") or COYOTE_NAME),
                )
            )
        for key, pw in (data.get("pawprints") or {}).items():
            if pw.get("address"):
                saved.append(
                    DeviceDescriptor(
                        kind="pawprint",
                        address=str(pw["address"]),
                        bluetooth_name=str(pw.get("name") or PAWPRINT_NAME),
                        key=str(key),
                    )
                )
        self._saved_devices = saved

        # Прочитать с устройства soft limits и балансы нельзя (BF только пишется),
        # поэтому помним то, что сами выставили, и повторяем при подключении.
        limits = coyote_data.get("limits") or {}
        self._coyote_config = {
            "soft_limit_a": _int(limits.get("soft_limit_a"), 200),
            "soft_limit_b": _int(limits.get("soft_limit_b"), 200),
            "freq_balance_a": _int(limits.get("freq_balance_a"), 0),
            "freq_balance_b": _int(limits.get("freq_balance_b"), 0),
            "int_balance_a": _int(limits.get("int_balance_a"), 0),
            "int_balance_b": _int(limits.get("int_balance_b"), 0),
        }

    def _persist_devices(self) -> None:
        if self.simulator_active:
            return  # виртуальные адреса в файл не пишем
        data = self._read_state()

        config = self._coyote_config
        if self.coyote is not None:
            config = {
                "soft_limit_a": self.coyote.soft_limit_a,
                "soft_limit_b": self.coyote.soft_limit_b,
                "freq_balance_a": self.coyote.freq_balance_a,
                "freq_balance_b": self.coyote.freq_balance_b,
                "int_balance_a": self.coyote.int_balance_a,
                "int_balance_b": self.coyote.int_balance_b,
            }
            data["coyote"] = {
                "name": self.coyote.descriptor.bluetooth_name if self.coyote.descriptor else COYOTE_NAME,
                "address": self.coyote.descriptor.address if self.coyote.descriptor else None,
                "limits": config,
            }
        data.setdefault("pawprints", {})
        for key, dev in sorted(self.pawprints.items()):
            desc = dev.descriptor
            data["pawprints"][key] = {
                "name": desc.bluetooth_name if desc else PAWPRINT_NAME,
                "address": desc.address if desc else None,
            }
        self._write_state(data)
        # Держим список сохранённых устройств в памяти актуальным.
        self._load_saved_devices()

    def _apply_coyote_config(self, device: CoyoteDevice) -> None:
        config = self._coyote_config
        device.soft_limit_a = config["soft_limit_a"]
        device.soft_limit_b = config["soft_limit_b"]
        device.freq_balance_a = config["freq_balance_a"]
        device.freq_balance_b = config["freq_balance_b"]
        device.int_balance_a = config["int_balance_a"]
        device.int_balance_b = config["int_balance_b"]

    # ----------------------------------------------------------------- connect / scan
    def start_connect(self) -> None:
        """Кнопка «Подключить»: скан и подключение всего, что найдено."""
        if self.simulator_active:
            self.log("simulator: enabled, BLE scan skipped")
            return
        self._start_scan("")

    def _start_scan(self, prefix: str) -> None:
        if self._reconnect_running:
            return
        self._reconnect_running = True
        future = asyncio.run_coroutine_threadsafe(self._scan_and_connect_async(prefix), self._loop)
        future.add_done_callback(self._on_connect_done)

    def _on_connect_done(self, future) -> None:
        self._reconnect_running = False
        self.notify_state()
        try:
            future.result()
        except Exception as error:  # noqa: BLE001
            self.log(f"connect scan failed: {error}")

    async def _scan_and_connect_async(self, prefix: str = "") -> None:
        from bleak import BleakScanner

        try:
            devices = await BleakScanner.discover()
        except Exception as error:  # noqa: BLE001
            self.log(f"{prefix}scan failed: {error}")
            return

        self.scan_results = [
            {
                "name": getattr(d, "name", None),
                "address": str(getattr(d, "address", "")),
                "rssi": getattr(d, "rssi", None),
            }
            for d in devices
        ]
        self.log(f"{prefix}scan: found {len(self.scan_results)} device(s)")

        await self._connect_found(devices, prefix)
        self._persist_devices()
        self.notify_state()

    async def _connect_found(self, devices, prefix: str = "") -> None:
        """Подключает всё найденное: сначала Coyote, затем PawPrint'ы.

        Одинаково работает и для кнопки «Подключить», и для авто-подключения.
        """
        by_name: dict[str, list] = {}
        for device in devices:
            name = getattr(device, "name", None)
            if name:
                by_name.setdefault(str(name), []).append(device)

        await self._connect_coyote(by_name.get(COYOTE_NAME, []), prefix)
        await self._connect_pawprints(by_name.get(PAWPRINT_NAME, []), prefix)

        if not by_name.get(COYOTE_NAME) and not by_name.get(PAWPRINT_NAME):
            self.log(
                f"{prefix}NOTE: no Coyote/PawPrint found. Put the PawPrint into pairing "
                f"mode by holding its button (shoulder lights blink white/blue)."
            )
            self._log_pairing_hint()

    def _saved_address(self, kind: str) -> set[str]:
        return {d.address for d in self._saved_devices if d.kind == kind and d.address}

    def _pick_saved(self, candidates: list, kind: str):
        """Предпочитаем устройство с сохранённым адресом, иначе первое найденное."""
        saved = self._saved_address(kind)
        for candidate in candidates:
            if str(getattr(candidate, "address", "")) in saved:
                return candidate
        return candidates[0] if candidates else None

    async def _connect_coyote(self, candidates: list, prefix: str = "") -> None:
        if not candidates or (self.coyote is not None and self.coyote.connected):
            return
        target = self._pick_saved(candidates, "coyote")
        address = str(getattr(target, "address", ""))
        if not address:
            return
        descriptor = DeviceDescriptor(kind="coyote", address=address, bluetooth_name=COYOTE_NAME)
        device = CoyoteDevice(descriptor)
        self._apply_coyote_config(device)
        # B1 от колеса и от команд должен доезжать до UI и до модулей.
        device.on_update = self._on_coyote_update
        device.on_wheel = lambda a, b: self._events.put(("wheel", a, b))
        try:
            await device.start(ble_device=target)
        except Exception as error:  # noqa: BLE001
            self.log(f"{prefix}coyote connect failed: {error}")
            return
        if device.connected:
            self.coyote = device
            self.log(f"{prefix}coyote connected: {address}")
        else:
            self.log(f"{prefix}coyote connect failed: {address}")

    async def _connect_pawprints(self, candidates: list, prefix: str = "") -> None:
        if not candidates:
            return
        saved_keys = {
            d.address: d.key for d in self._saved_devices if d.kind == "pawprint" and d.address and d.key
        }
        for candidate in candidates:
            address = str(getattr(candidate, "address", ""))
            if not address:
                continue
            key = saved_keys.get(address) or self._free_pawprint_key()
            existing = self.pawprints.get(key)
            if existing is not None and existing.connected:
                continue
            descriptor = DeviceDescriptor(
                kind="pawprint", address=address, bluetooth_name=PAWPRINT_NAME, key=key
            )
            device = PawPrintDevice(key, descriptor)
            try:
                await device.start(ble_device=candidate)
            except Exception as error:  # noqa: BLE001
                self.log(f"{prefix}pawprint {key} connect failed: {error}")
                continue
            if device.connected:
                self.pawprints[key] = device
                # События из BLE-потока складываем в очередь: модуль получит их
                # в Tk-потоке через pump_module_events.
                device.on_raw(lambda frame, k=key: self._events.put(("frame", k, frame)))
                device.on_event(lambda event, k=key: self._events.put(("event", k, event)))
                self.log(f"{prefix}pawprint {key} connected: {address}")
            else:
                self.log(f"{prefix}pawprint {key} connect failed: {address}")

    def _free_pawprint_key(self) -> str:
        index = 1
        while f"pawprint-{index}" in self.pawprints:
            index += 1
        return f"pawprint-{index}"

    def reconnect_if_needed(self) -> None:
        """Периодический авто-поиск: подключаем то, чего не хватает.

        Сканируем только когда есть незакрытая потребность (Coyote не подключён
        или сохранённый PawPrint отвалился), чтобы не жечь эфир впустую.
        """
        if self._reconnect_running or not self._needs_scan():
            return
        self._start_scan("auto: ")

    def _needs_scan(self) -> bool:
        if self.simulator_active:
            return False
        if self.coyote is None or not self.coyote.connected:
            return True
        saved_keys = {d.key for d in self._saved_devices if d.kind == "pawprint" and d.key}
        connected_keys = {key for key, dev in self.pawprints.items() if dev.connected}
        return bool(saved_keys - connected_keys)

    # ----------------------------------------------------------------- lifecycle
    def start(self) -> None:
        self.started = True
        self.log("engine started")
        self._restart_module()
        self.notify_state()

    def stop(self) -> None:
        self.started = False
        self._stop_module()
        if self.simulator_active:
            try:
                self.disable_simulator()
            except Exception as error:  # noqa: BLE001
                self.log(f"simulator: disable failed: {error}")
        self.log("engine stopped")
        self.notify_state()

    # ----------------------------------------------------------------- симулятор
    def enable_simulator(self, pawprints: int = 2) -> None:
        """Подключает виртуальные Coyote и PawPrint вместо железа."""
        if self.simulator_active:
            return
        from .simulator import SimulatedCoyote, SimulatedPawPrint

        coyote = SimulatedCoyote(
            DeviceDescriptor(kind="coyote", address="SIM-COYOTE", bluetooth_name=COYOTE_NAME)
        )
        self._apply_coyote_config(coyote)
        coyote.on_update = self._on_coyote_update
        coyote.on_wheel = lambda a, b: self._events.put(("wheel", a, b))
        asyncio.run_coroutine_threadsafe(coyote.start(), self._loop).result(timeout=5)
        self.coyote = coyote
        self.sim_coyote = coyote

        for index in range(1, max(1, pawprints) + 1):
            key = f"pawprint-{index}"
            device = SimulatedPawPrint(
                key,
                DeviceDescriptor(
                    kind="pawprint",
                    address=f"SIM-PAW-{index}",
                    bluetooth_name=PAWPRINT_NAME,
                    key=key,
                ),
            )
            asyncio.run_coroutine_threadsafe(device.start(), self._loop).result(timeout=5)
            self.pawprints[key] = device
            self.sim_pawprints[key] = device
            device.on_raw(lambda frame, k=key: self._events.put(("frame", k, frame)))
            device.on_event(lambda event, k=key: self._events.put(("event", k, event)))

        self.simulator_active = True
        self.log(f"simulator: enabled (Coyote + {pawprints} PawPrint)")
        self.notify_state()

    def disable_simulator(self) -> None:
        if not self.simulator_active:
            return
        coyote, self.sim_coyote = self.sim_coyote, None
        if coyote is not None:
            asyncio.run_coroutine_threadsafe(coyote.stop(), self._loop).result(timeout=5)
        for key, device in list(self.sim_pawprints.items()):
            asyncio.run_coroutine_threadsafe(device.stop(), self._loop).result(timeout=5)
            self.pawprints.pop(key, None)
        self.sim_pawprints.clear()
        self.coyote = None
        self.simulator_active = False
        self.log("simulator: disabled")
        self.notify_state()

    # ------------------------------------------------------- user module
    @property
    def module_name(self) -> Optional[str]:
        """Имя загруженного модуля (без пути) или None."""
        host = self._module_host
        return Path(host.path).name if host is not None else None

    def set_user_module(self, path: str | None) -> None:
        self.user_module_path = path or None
        # Если движок уже запущен — перезагружаем сессию на новом файле.
        self._restart_module()

    def stop_user_module(self) -> None:
        """Stop the running user module session; devices and engine stay on.

        This is the public path used when the user closes a module window: the
        module gets its ``shutdown`` call, its timers are cancelled and its
        windows are closed without asking to stop the session again. The module
        file stays selected, so the session can be started again.
        """
        self._stop_module()
        self.notify_state()

    def _restart_module(self) -> None:
        self._stop_module()
        if not self.started or not self.user_module_path:
            return
        host = ModuleHost(self, self.user_module_path)
        try:
            host.start()
        except Exception as error:  # noqa: BLE001
            self.log(f"module load failed: {error}")
            return
        self._module_host = host
        self._last_tick = time.monotonic()
        self.notify_state()

    def _stop_module(self) -> None:
        host, self._module_host = self._module_host, None
        if host is None:
            return
        try:
            host.stop()
        except Exception as error:  # noqa: BLE001
            self.log(f"module shutdown failed: {error}")

    def tick_module(self) -> None:
        """Периодическая логика модуля. Вызывается из UI-потока ~20 раз в секунду."""
        host = self._module_host
        if host is None:
            return
        now = time.monotonic()
        dt_ms = (now - self._last_tick) * 1000.0
        self._last_tick = now
        if dt_ms > 500.0:
            self.log(f"module: tick took ~{dt_ms:.0f} ms — the module may be blocking the UI")
        host.tick(dt_ms)

    def pump_module_events(self) -> None:
        """Достаёт события из очереди и сразу отдаёт модулю. Вызывается ~100 раз в секунду."""
        host = self._module_host
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                return
            if host is not None:
                host.dispatch(event)

    def post_module_event(self, event: tuple) -> None:
        """Кладёт событие в очередь модуля (можно из любого потока)."""
        self._events.put(event)
