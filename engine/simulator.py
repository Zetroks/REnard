"""Виртуальные устройства: Coyote и PawPrint без железа.

Нужны, чтобы проверять логику приложения и модулей без подключённого оборудования:
устройства ведут себя как настоящие (интенсивность, волны, кадры D0), только не
отправляют BLE-пакеты.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from .device import (
    CoyoteDevice,
    DeviceDescriptor,
    DeviceEvent,
    PawPrintDevice,
    RawFrame,
)


class _VirtualClient:
    """Заглушка bleak-клиента: нужна только чтобы проверки «подключено» проходили."""

    is_connected = True


class SimulatedCoyote(CoyoteDevice):
    """Coyote без BLE: логика волн и очередей та же, кадры просто записываются."""

    def __init__(self, descriptor: DeviceDescriptor) -> None:
        super().__init__(descriptor)
        self.battery = 100
        self.simulated = True

    async def start(self, ble_device=None) -> None:  # noqa: BLE001 - сигнатура общая
        self._loop = asyncio.get_running_loop()
        self._client = _VirtualClient()  # type: ignore[assignment]
        self.connected = True
        self._muted = False

    async def stop(self) -> None:
        self._ambient = {"A": None, "B": None}
        self._temp = {"A": None, "B": None}
        self._temp_base = {"A": None, "B": None}
        self._clear_live()
        task, self._pulse_task = self._pulse_task, None
        if task is not None:
            task.cancel()
        self._client = None
        self.connected = False

    def _schedule(self, coroutine) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(coroutine, loop)

    async def _write(self, payload: bytes) -> None:
        # Никакого BLE: только фиксируем кадр для осциллограмм.
        self._record_frame(payload)


class SimulatedPawPrint(PawPrintDevice):
    """PawPrint без BLE: кадры D0 генерируются из состояния симулятора."""

    def __init__(self, key: str, descriptor: DeviceDescriptor) -> None:
        super().__init__(key, descriptor)
        self.simulated = True
        self.battery = 90
        self.color = self.led_color
        self.indicator_color = self.color
        self.button_pressed = False
        self.acceleration = 0
        self.angle_x = 0
        self.angle_y = 0
        self.angle_z = 0
        self.external_voltage = 0
        self.shoulder_color = 0
        self.shoulder_blink: Optional[tuple[int, int, int]] = None
        self._task: Optional[asyncio.Task] = None
        self._sequence = 0

    @property
    def connected(self) -> bool:
        return self._connected

    async def start(self, ble_device=None) -> None:  # noqa: BLE001 - сигнатура общая
        self._loop = asyncio.get_running_loop()
        self._connected = True
        self._task = self._loop.create_task(self._emit_loop())

    async def stop(self) -> None:
        self._connected = False
        task, self._task = self._task, None
        if task is not None:
            task.cancel()

    async def _emit_loop(self) -> None:
        while self._connected:
            self.indicator_color = self.color
            self._dispatch_raw(
                RawFrame(
                    color=self.color,
                    sequence=self._sequence,
                    button_pressed=self.button_pressed,
                    acceleration=self.acceleration,
                    angle_x=self.angle_x,
                    angle_y=self.angle_y,
                    angle_z=self.angle_z,
                    external_voltage=self.external_voltage,
                )
            )
            self._sequence = (self._sequence + 1) % 256
            self.frame_count += 1
            await asyncio.sleep(0.1)

    # ---------------------------------------------------------- вместо BLE
    def set_led(self, color) -> None:  # type: ignore[override]
        self.shoulder_color = int(color)

    def set_led_blink(self, color1, color2, speed) -> None:  # type: ignore[override]
        self.shoulder_color = int(color1)
        self.shoulder_blink = (int(color1), int(color2), int(speed))

    def reset_param(self) -> None:
        """Сброс параметра триггера (0x5F) — в симуляторе просто событие."""
        self._dispatch_event(DeviceEvent(kind="reset", event_id=0, param=0))
