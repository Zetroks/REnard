from __future__ import annotations

import asyncio
import time

from dataclasses import dataclass
from enum import IntEnum
from typing import Callable, Optional

from .waveform import FrameQueue, WaveFrame, WavePlayer, Waveform

try:  # DG-LAB BLE SDK: https://pypi.org/project/DGLAB-controller-python/
    from dg_lab_devices import PawPrints
except ImportError as error:  # pragma: no cover - подсказка при отсутствии зависимости
    raise ImportError(
        "Не найден пакет dg_lab_devices. Установите его: "
        "pip install DGLAB-controller-python"
    ) from error


SERVICE_UUID = "0000180c-0000-1000-8000-00805f9b34fb"
CHAR_WRITE_UUID = "0000150a-0000-1000-8000-00805f9b34fb"  # Write: commands
CHAR_NOTIFY_UUID = "0000150b-0000-1000-8000-00805f9b34fb"  # Notify: responses
CHAR_BATTERY_UUID = "00001500-0000-1000-8000-00805f9b34fb"  # Read/Notify: battery


COYOTE_NAME = "47L121000"
PAWPRINT_NAME = "47L120300"

# Основной цвет индикатора, 0x01-0x06 (0x01 = жёлтый).
# Команда 0x50 требует валидный цвет, поэтому 0x00 не используем.
PAWPRINT_LED_COLOR = 0x01


def _pawprint_indicator_color(key: str) -> int:
    """Свой цвет основного индикатора на устройство: pawprint-1 -> 1, -2 -> 2, ..."""
    suffix = key.rsplit("-", 1)[-1]
    index = int(suffix) if suffix.isdigit() else 1
    return (index - 1) % 6 + 1


class LedColor(IntEnum):
    """Цвета плечевых огней PawPrint. IntEnum — можно передавать куда ждут int."""

    OFF = 0x00
    YELLOW = 0x01
    RED = 0x02
    PURPLE = 0x03
    BLUE = 0x04
    CYAN = 0x05
    GREEN = 0x06
    WHITE = 0x07


@dataclass
class RawFrame:
    """Raw D0 frame from a PawPrint, delivered every ~100 ms while raw mode is on."""

    color: int = 0
    sequence: int = 0
    button_pressed: bool = False
    acceleration: int = 0
    angle_x: int = 0
    angle_y: int = 0
    angle_z: int = 0
    external_voltage: int = 0


def _to_int8(value: int) -> int:
    """Углы в протоколе PawPrint знаковые: байт 0..255 -> -128..127."""
    return value - 256 if value > 127 else value


def _make_frame(freqs, ints) -> Optional["WaveFrame"]:
    """Кадр из произвольных последовательностей: 4 частоты (1…255) и 4 интенсивности (0…100)."""
    try:
        freq_values = tuple(max(1, min(255, int(value))) for value in freqs)
        int_values = tuple(max(0, min(100, int(value))) for value in ints)
    except (TypeError, ValueError):
        return None
    if len(freq_values) != 4 or len(int_values) != 4:
        return None
    return WaveFrame(freq_values, int_values)  # type: ignore[arg-type]



@dataclass
class DeviceEvent:
    kind: str  # e.g. "activate" | "deactivate" | "param_change"
    event_id: int = 0
    param: int = 0


@dataclass
class DeviceDescriptor:
    """Описание устройства, которое можно подключить."""

    kind: str  # "coyote" | "pawprint"
    address: str
    bluetooth_name: str
    key: str | None = None  # для pawprint: ключ в словаре


class _ProtocolPawPrints(PawPrints):
    """PawPrints с исправленной командой включения D0-режима.

    В dg_lab_devices 0.1.0 `set_physical_data_mode()` пишет
    `0x50 <color> 0xD0` + 14 нулей, то есть на месте обязательного `0x01`
    (первый байт настроек режима) стоит `0x00`. По протоколу DG-LAB команда
    должна быть 17 байт: `0x50 <color> 0xD0 0x01` + 13 нулей.
    """

    async def set_physical_data_mode(self, color: int = PAWPRINT_LED_COLOR) -> None:
        await self._write_50(bytes([color, 0xD0, 0x01]) + b"\x00" * 13)


class PawPrintDevice:
    """Обёртка над PawPrint 1.1 (dg_lab_devices.PawPrints).

    Отвечает за: коннект, включение D0-режима (raw-кадры каждые ~100 мс),
    преобразование кадров в RawFrame и событий 0x5A/0x5B/0x5C в DeviceEvent.
    Основной индикатор красится в свой цвет для каждого устройства, чтобы
    несколько PawPrint'ов различались визуально.
    """

    def __init__(self, key: str, descriptor: DeviceDescriptor) -> None:
        self.key = key
        self.descriptor = descriptor
        self.battery: Optional[int] = None
        self.indicator_color: Optional[int] = None
        # Свой цвет основного индикатора: pawprint-1 -> 1, pawprint-2 -> 2, ...
        self.led_color = _pawprint_indicator_color(key)
        self.raw_frame: Optional[RawFrame] = None
        self.events: list[DeviceEvent] = []
        # Счётчик кадров: UI по нему понимает, что данные обновились.
        self.frame_count: int = 0
        self._connected = False
        self._device: Optional[PawPrints] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._raw_callbacks: list[Callable[[RawFrame], None]] = []
        self._event_callbacks: list[Callable[[DeviceEvent], None]] = []

    # ------------------------------------------------------------------ input
    def on_raw(self, callback: Callable[[RawFrame], None]) -> None:
        self._raw_callbacks.append(callback)

    def on_event(self, callback: Callable[[DeviceEvent], None]) -> None:
        self._event_callbacks.append(callback)

    def _dispatch_raw(self, frame: RawFrame) -> None:
        self.raw_frame = frame
        for callback in list(self._raw_callbacks):
            callback(frame)

    def _dispatch_event(self, event: DeviceEvent) -> None:
        self.events.append(event)
        for callback in list(self._event_callbacks):
            callback(event)

    # ------------------------------------------------- callbacks from the SDK
    # SDK вызывает синхронные обработчики прямо из notify-колбэка bleak,
    # то есть в том же asyncio-потоке, где живёт Engine.
    def _handle_physical(
        self,
        color: int,
        sequence: int,
        pressed: int,
        acceleration: int,
        angle_x: int,
        angle_y: int,
        angle_z: int,
        external_voltage: int,
    ) -> None:
        self.indicator_color = color
        self.frame_count += 1
        self._dispatch_raw(
            RawFrame(
                color=color,
                sequence=sequence,
                button_pressed=bool(pressed),
                acceleration=acceleration,
                angle_x=_to_int8(angle_x),
                angle_y=_to_int8(angle_y),
                angle_z=_to_int8(angle_z),
                external_voltage=external_voltage,
            )
        )

    def _handle_status(self, color: int, device_type: int, battery: int) -> None:
        self.indicator_color = color
        self.battery = battery

    def _handle_trigger(self, color: int, event_id: int, param: int) -> None:
        self._dispatch_event(DeviceEvent(kind="activate", event_id=event_id, param=param))

    def _handle_untrack(self, color: int, event_id: int) -> None:
        self._dispatch_event(DeviceEvent(kind="deactivate", event_id=event_id, param=0))

    def _handle_param_change(self, color: int, event_id: int, param: int) -> None:
        self._dispatch_event(DeviceEvent(kind="param_change", event_id=event_id, param=param))

    # ------------------------------------------------------------------- LEDs
    # Плечевые огни: 0 — выключить, 1 жёлтый, 2 красный, 3 фиолетовый,
    # 4 синий, 5 голубой, 6 зелёный, 7 белый. Основной индикатор задаётся
    # цветом в команде 0x50 (см. PAWPRINT_LED_COLOR).
    def set_led(self, color: LedColor | int) -> None:
        """Постоянный цвет плечевых огней."""
        self._call_led("set_led", max(0, min(7, int(color))))

    def set_led_blink(self, color1: LedColor | int, color2: LedColor | int, speed: int) -> None:
        """Мигание двумя цветами: speed 1 — медленно, 2 — быстро, 3 — стоп."""
        self._call_led(
            "set_led_blink",
            max(0, min(7, int(color1))),
            max(0, min(7, int(color2))),
            max(1, min(3, speed)),
        )

    def reset_param(self) -> None:
        """0x5F: сбросить параметр текущего триггера в 0 (активные состояния не трогает)."""
        device = self._device
        loop = self._loop
        if device is None or loop is None or loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(device.reset_param(), loop)

    def _call_led(self, method: str, *args) -> None:
        device = self._device
        loop = self._loop
        if device is None or loop is None or loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(getattr(device, method)(*args), loop)

    # ----------------------------------------------------------------- lifecycle
    @property
    def connected(self) -> bool:
        device = self._device
        if not self._connected or device is None:
            return False
        client = device.client
        return bool(client is not None and client.is_connected)

    async def start(self, ble_device=None) -> None:
        if self.connected:
            return

        address = getattr(ble_device, "address", None) or self.descriptor.address or None
        self._loop = asyncio.get_running_loop()
        device = _ProtocolPawPrints(
            address=address,
            name=self.descriptor.bluetooth_name or PAWPRINT_NAME,
        )
        device.on_physical(self._handle_physical)
        device.on_status(self._handle_status)
        device.on_trigger(self._handle_trigger)
        device.on_untrack(self._handle_untrack)
        device.on_param_change(self._handle_param_change)

        try:
            await device.connect()
            # 1) No-trigger mode — обязательно сразу после подключения,
            #    иначе PawPrint отключается.
            await device.set_trigger_mode_none(color=self.led_color)
            # 2) D0 raw mode — сырые данные каждые ~100 мс.
            await device.set_physical_data_mode(color=self.led_color)
        except Exception as error:  # noqa: BLE001 - ошибки bleak/SDK логируем и не роняем движок
            print(f"[pawprint {self.key}] connect failed: {error}")
            self._connected = False
            self._device = None
            try:
                await device.disconnect()
            except Exception:  # noqa: BLE001
                pass
            return

        self._device = device
        self._connected = True
        print(f"[pawprint {self.key}] connected, D0 raw mode on ({address})")

    async def stop(self) -> None:
        device, self._device = self._device, None
        self._connected = False
        if device is None:
            return
        try:
            await device.disconnect()
        except Exception as error:  # noqa: BLE001
            print(f"[pawprint {self.key}] disconnect failed: {error}")


# --- Coyote 3.0, Bluetooth protocol V3 -------------------------------------
# Команды пишутся в 0x150A, ответы приходят в 0x150B, батарея — 0x1500.
COYOTE_B0 = 0xB0  # интенсивность + данные импульсов, каждые 100 мс
COYOTE_BF = 0xBF  # soft limits + балансы (действует сразу, без ответа)
COYOTE_B1 = 0xB1  # ответ: актуальные интенсивности A/B

# Режим интерпретации интенсивности канала в B0 (по 2 бита на канал).
COYOTE_MODE_KEEP = 0b00  # не менять
COYOTE_MODE_ADD = 0b01  # прибавить
COYOTE_MODE_SUB = 0b10  # вычесть
COYOTE_MODE_SET = 0b11  # установить абсолютное значение

COYOTE_FRAME_INTERVAL = 0.1  # B0 уходит каждые 100 мс

# «Тишина» для канала: интенсивность 101 вне диапазона, поэтому устройство
# отбрасывает все четыре пары и канал молчит.
COYOTE_SILENT_FREQS = bytes([10, 10, 10, 10])
COYOTE_SILENT_INTS = bytes([101, 101, 101, 101])


class CoyoteDevice:
    """Coyote 3.0 (выход).

    Реализовано: подключение, BF (soft limits + балансы) сразу после коннекта,
    батарея, приём B1 (в том числе от физического колеса), установка
    интенсивности через B0, поток импульсов B0 каждые 100 мс, мгновенный стоп.
    """

    def __init__(self, descriptor: DeviceDescriptor) -> None:
        self.descriptor = descriptor
        self.connected = False
        self.battery: Optional[int] = None
        self.intensity_a: int = 0
        self.intensity_b: int = 0
        self.soft_limit_a: int = 200
        self.soft_limit_b: int = 200
        # Балансы частоты/интенсивности, 0..255, живут в устройстве между включениями.
        self.freq_balance_a: int = 0
        self.freq_balance_b: int = 0
        self.int_balance_a: int = 0
        self.int_balance_b: int = 0
        self.temp_intensity_a: int = 0
        self.temp_intensity_b: int = 0
        self.temp_duration_ms: int = 0
        self._muted: bool = False
        self._client = None  # bleak client, set on start()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._seq: int = 0
        # Колбэк «состояние изменилось» (B1 от колеса или команды) — для UI.
        self.on_update: Optional[Callable[[], None]] = None
        # Колбэк «колесо крутили» (B1 с seq = 0) — для модулей.
        self.on_wheel: Optional[Callable[[int, int], None]] = None
        # Волны: у каждого канала свой ambient и свой одноразовый temp.
        self._ambient: dict[str, Optional[WavePlayer]] = {"A": None, "B": None}
        self._temp: dict[str, Optional[WavePlayer]] = {"A": None, "B": None}
        self._temp_base: dict[str, Optional[int]] = {"A": None, "B": None}
        # Живая очередь кадров, которую наполняет модуль.
        self._live: dict[str, Optional[FrameQueue]] = {"A": None, "B": None}
        # Кадр, который играет в текущем окне 100 мс (чтобы не вычитывать очередь дважды).
        self._frame_now: dict[str, Optional[WaveFrame]] = {"A": None, "B": None}
        self._pulse_task: Optional[asyncio.Task] = None
        # Последние реально отправленные импульсы — для осциллограмм в UI.
        self.pulse_seq: int = 0
        self.last_pulse_a: tuple[tuple[int, int], ...] = ()
        self.last_pulse_b: tuple[tuple[int, int], ...] = ()

    # ------------------------------------------------------------------ output
    def set_strength(self, channel: str, value: int) -> None:
        channel = channel.upper()
        if channel == "A":
            self.intensity_a = max(0, min(self.soft_limit_a, value))
        elif channel == "B":
            self.intensity_b = max(0, min(self.soft_limit_b, value))
        else:
            return
        self._write_strength(channel)

    def add_strength(self, channel: str, step: int) -> None:
        self.set_strength(channel, self._current(channel) + step)

    def reduce_strength(self, channel: str, step: int) -> None:
        self.set_strength(channel, self._current(channel) - step)

    def _current(self, channel: str) -> int:
        return self.intensity_a if channel in ("A", "a") else self.intensity_b

    def set_soft_limit(self, channel: str, value: int) -> None:
        if channel in ("A", "a"):
            self.soft_limit_a = max(0, min(200, value))
            self.intensity_a = min(self.intensity_a, self.soft_limit_a)
        elif channel in ("B", "b"):
            self.soft_limit_b = max(0, min(200, value))
            self.intensity_b = min(self.intensity_b, self.soft_limit_b)
        else:
            return
        self._schedule(self._send_soft_limits())

    def set_frequency_balance(self, channel: str, value: int) -> None:
        value = max(0, min(255, value))
        if channel.upper() == "A":
            self.freq_balance_a = value
        elif channel.upper() == "B":
            self.freq_balance_b = value
        else:
            return
        self._schedule(self._send_soft_limits())

    def set_intensity_balance(self, channel: str, value: int) -> None:
        value = max(0, min(255, value))
        if channel.upper() == "A":
            self.int_balance_a = value
        elif channel.upper() == "B":
            self.int_balance_b = value
        else:
            return
        self._schedule(self._send_soft_limits())

    def set_temp_intensity(self, channel: str, value: int, duration_ms: int) -> None:
        # Команды для временного изменения интенсивности в BLE-протоколе нет:
        # это логика приложения (B0 в течение duration_ms и возврат назад).
        if channel in ("A", "a"):
            self.temp_intensity_a = max(0, min(200, value))
            self.temp_duration_ms = duration_ms
        elif channel in ("B", "b"):
            self.temp_intensity_b = max(0, min(200, value))
            self.temp_duration_ms = duration_ms

    # -------------------------------------------------------- поток импульсов
    @property
    def streaming(self) -> bool:
        if any(player is not None for player in self._ambient.values()):
            return True
        if any(player is not None for player in self._temp.values()):
            return True
        return any(queue is not None and len(queue) > 0 for queue in self._live.values())

    # ------------------------------------------------------------ живая очередь
    def append_waveform(self, freqs, ints, channel: str = "A") -> None:
        """Добавить один кадр (4 частоты, 4 интенсивности) в очередь канала."""
        self.append_waveforms([(freqs, ints)], channel)

    def append_waveforms(self, frames, channel: str = "A") -> None:
        """Добавить несколько кадров сразу: [(freqs, ints), ...]."""
        channel = channel.upper()
        if channel not in ("A", "B"):
            return
        queue = self._live.get(channel)
        if queue is None:
            queue = self._live[channel] = FrameQueue()
        for item in frames:
            try:
                freqs, ints = item
                frame = _make_frame(freqs, ints)
            except (TypeError, ValueError):
                continue
            if frame is not None:
                queue.append(frame)
        self._ensure_pulse_task()

    def pending_frames(self, channel: str = "A") -> int:
        queue = self._live.get(channel.upper())
        return len(queue) if queue is not None else 0

    def clear_waveform(self, channel: str = "A") -> None:
        queue = self._live.get(channel.upper())
        if queue is not None:
            queue.clear()

    @staticmethod
    def _now_ms() -> float:
        return time.monotonic() * 1000.0

    def play_ambient(
        self, waveform: Optional[Waveform], channel: str = "A", loop: bool = True
    ) -> None:
        """Постоянная волна канала. `None` — снять волну с канала."""
        channel = channel.upper()
        if channel not in ("A", "B"):
            return
        if waveform is None:
            self._ambient[channel] = None
        else:
            self._ambient[channel] = WavePlayer(waveform, loop=loop, started_ms=self._now_ms())
        self._ensure_pulse_task()

    def play_temp(
        self,
        waveform: Optional[Waveform],
        channel: str = "A",
        intensity_delta: int = 0,
    ) -> None:
        """Временная волна: один раз, потом возвращается ambient.

        `intensity_delta` — на сколько поднять/опустить интенсивность канала на время
        временной волны (база восстанавливается, когда она доиграет или её снимут).
        `None` — снять временную волну.
        """
        channel = channel.upper()
        if channel not in ("A", "B"):
            return
        if waveform is None:
            self._finish_temp(channel)
            self._ensure_pulse_task()
            return

        self._temp[channel] = WavePlayer(waveform, loop=False, started_ms=self._now_ms())
        if intensity_delta:
            self._start_temp_delta(channel, intensity_delta)
        self._ensure_pulse_task()

    def is_ambient_playing(self, channel: str = "A") -> bool:
        return self._ambient.get(channel.upper()) is not None

    def is_temp_playing(self, channel: str = "A") -> bool:
        return self._temp.get(channel.upper()) is not None

    def stop_pulses(self) -> None:
        for channel in ("A", "B"):
            self._finish_temp(channel)
        self._ambient = {"A": None, "B": None}
        self._clear_live()
        self._cancel_pulse_task()
        self._schedule(self._write(self._build_b0()))

    def _clear_live(self) -> None:
        for channel in ("A", "B"):
            queue = self._live.get(channel)
            if queue is not None:
                queue.clear()
            self._frame_now[channel] = None

    # Совместимость с тестовой панелью: постоянный выход из одной пары кадров.
    # Панель разрешает 1…255 — значения вне 10…240 уходят как есть (для опытов).
    def start_pulse_stream(self, channel: str, freqs: list[int], ints: list[int]) -> None:
        if len(freqs) != 4 or len(ints) != 4:
            return
        self.play_ambient(Waveform.constant(freqs, ints, extended=True), channel)

    def stop_pulse_stream(self) -> None:
        self.stop_pulses()

    # --------------------------------------------------- временная интенсивность
    def _soft_limit(self, channel: str) -> int:
        return self.soft_limit_a if channel == "A" else self.soft_limit_b

    def _start_temp_delta(self, channel: str, delta: int) -> None:
        base = self.intensity_a if channel == "A" else self.intensity_b
        self._temp_base[channel] = base
        self.set_strength(channel, base + delta)

    def _finish_temp(self, channel: str) -> None:
        """Снимает временную волну и возвращает интенсивность к базе."""
        self._temp[channel] = None
        base = self._temp_base.get(channel)
        if base is None:
            return
        self._temp_base[channel] = None
        self.set_strength(channel, base)

    # --------------------------------------------------------------- цикл B0
    def _ensure_pulse_task(self) -> None:
        if self._loop is None or self._client is None:
            return
        task = self._pulse_task
        if task is not None and not task.done():
            return  # цикл уже идёт, не перезапускаем (иначе сбивается ритм)
        self._schedule(self._start_pulse_task())

    async def _start_pulse_task(self) -> None:
        task, self._pulse_task = self._pulse_task, None
        if task is not None:
            task.cancel()
        self._pulse_task = asyncio.get_running_loop().create_task(self._pulse_loop())

    async def _pulse_loop(self) -> None:
        try:
            while self.streaming:
                self._advance("A")
                self._advance("B")
                await self._write(self._build_b0(*self._pulse_fields()))
                await asyncio.sleep(COYOTE_FRAME_INTERVAL)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001
            print(f"[coyote] pulse stream stopped: {error}")
            return
        # Волны кончились сами (нециклическая без ambient) — гасим выход.
        await self._write(self._build_b0())

    def _cancel_pulse_task(self) -> None:
        task, self._pulse_task = self._pulse_task, None
        loop = self._loop
        if task is not None and loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(task.cancel)

    def _advance(self, channel: str) -> None:
        """Выбирает кадр на следующее окно: temp → живая очередь → ambient."""
        now = self._now_ms()
        frame = None
        temp = self._temp.get(channel)
        if temp is not None:
            frame = temp.frame_at(now)
            if frame is None:
                self._finish_temp(channel)  # одноразовая закончилась
        if frame is None:
            queue = self._live.get(channel)
            if queue is not None:
                frame = queue.pop()
        if frame is None:
            ambient = self._ambient.get(channel)
            if ambient is not None:
                frame = ambient.frame_at(now)
        self._frame_now[channel] = frame

    def _channel_pulse(self, channel: str) -> tuple[bytes, bytes]:
        frame = self._frame_now.get(channel)
        if frame is None:
            return COYOTE_SILENT_FREQS, COYOTE_SILENT_INTS
        return frame.bytes()

    def _pulse_fields(self) -> tuple[bytes, bytes, bytes, bytes]:
        """Данные импульсов для B0: у каждого канала своя волна, иначе тишина."""
        a_freq, a_int = self._channel_pulse("A")
        b_freq, b_int = self._channel_pulse("B")
        return a_freq, a_int, b_freq, b_int

    def disable_output(self) -> None:
        """Мгновенная остановка: интенсивность 0/0 и тишина, волны снимаются."""
        for channel in ("A", "B"):
            self._temp[channel] = None
            self._temp_base[channel] = None
        self._ambient = {"A": None, "B": None}
        self._clear_live()
        self._cancel_pulse_task()
        self.intensity_a = 0
        self.intensity_b = 0
        self.temp_intensity_a = 0
        self.temp_intensity_b = 0
        self._muted = True
        payload = self._build_b0(
            mode_a=COYOTE_MODE_SET, mode_b=COYOTE_MODE_SET, set_a=0, set_b=0
        )
        self._schedule(self._write(payload))
        print("[coyote] output disabled")

    # -------------------------------------------------------------- B0 / BF
    def _build_b0(
        self,
        a_freq: bytes = COYOTE_SILENT_FREQS,
        a_int: bytes = COYOTE_SILENT_INTS,
        b_freq: bytes = COYOTE_SILENT_FREQS,
        b_int: bytes = COYOTE_SILENT_INTS,
        *,
        seq: int = 0,
        mode_a: int = COYOTE_MODE_KEEP,
        mode_b: int = COYOTE_MODE_KEEP,
        set_a: int = 0,
        set_b: int = 0,
    ) -> bytes:
        return bytes(
            [COYOTE_B0, (seq << 4) | (mode_a << 2) | mode_b, set_a & 0xFF, set_b & 0xFF]
            + list(a_freq) + list(a_int) + list(b_freq) + list(b_int)
        )

    def _write_strength(self, channel: str) -> None:
        if channel == "A":
            mode_a, mode_b = COYOTE_MODE_SET, COYOTE_MODE_KEEP
            set_a, set_b = self.intensity_a, 0
        else:
            mode_a, mode_b = COYOTE_MODE_KEEP, COYOTE_MODE_SET
            set_a, set_b = 0, self.intensity_b
        self._seq = self._seq % 15 + 1  # 1..15, ненулевой => ждём B1
        payload = self._build_b0(
            *self._pulse_fields(),
            seq=self._seq,
            mode_a=mode_a,
            mode_b=mode_b,
            set_a=set_a,
            set_b=set_b,
        )
        self._schedule(self._write(payload))

    async def _send_soft_limits(self) -> None:
        payload = bytes(
            [
                COYOTE_BF,
                self.soft_limit_a,
                self.soft_limit_b,
                self.freq_balance_a,
                self.freq_balance_b,
                self.int_balance_a,
                self.int_balance_b,
            ]
        )
        await self._write(payload)

    async def _write(self, payload: bytes) -> None:
        client = self._client
        if client is None or not client.is_connected:
            return
        try:
            await client.write_gatt_char(CHAR_WRITE_UUID, payload, response=False)
        except Exception as error:  # noqa: BLE001
            print(f"[coyote] write failed: {error}")
            return
        self._record_frame(payload)

    def _record_frame(self, payload: bytes) -> None:
        """Запоминает отправленный кадр: UI рисует по нему осциллограмму."""
        if payload and payload[0] == COYOTE_B0 and len(payload) == 20:
            self.last_pulse_a = tuple(zip(payload[4:8], payload[8:12]))
            self.last_pulse_b = tuple(zip(payload[12:16], payload[16:20]))
            self.pulse_seq += 1

    def _schedule(self, coroutine) -> None:
        loop = self._loop
        if loop is None or loop.is_closed() or self._client is None:
            return
        asyncio.run_coroutine_threadsafe(coroutine, loop)

    # ---------------------------------------------------------- notifications
    def _on_notify(self, sender, data) -> None:
        payload = bytes(data) if data is not None else b""
        if len(payload) >= 4 and payload[0] == COYOTE_B1:
            # B1: заголовок, номер последовательности, интенсивность A, интенсивность B.
            # seq == 0 — изменение сделано физическим колесом.
            sequence = payload[1]
            intensity_a, intensity_b = payload[2], payload[3]
            changed = intensity_a != self.intensity_a or intensity_b != self.intensity_b
            self.intensity_a = intensity_a
            self.intensity_b = intensity_b
            if changed and self.on_update is not None:
                self.on_update()
            if sequence == 0 and self.on_wheel is not None:
                self.on_wheel(intensity_a, intensity_b)

    def _on_battery(self, sender, data) -> None:
        payload = bytes(data) if data is not None else b""
        if payload:
            self.battery = payload[0]

    async def _read_battery(self) -> None:
        client = self._client
        if client is None:
            return
        try:
            value = await client.read_gatt_char(CHAR_BATTERY_UUID)
            if value:
                self.battery = value[0]
        except Exception:  # noqa: BLE001 - не все прошивки отдают 0x1500
            pass

    # ----------------------------------------------------------------- lifecycle
    async def start(self, ble_device=None) -> None:
        from bleak import BleakClient  # imported here to keep core import-light

        if self.connected:
            return
        if ble_device is None:
            from bleak import BleakScanner

            if self.descriptor.address:
                ble_device = await BleakScanner.find_device_by_address(self.descriptor.address)
            else:
                ble_device = await BleakScanner.find_device_by_name(COYOTE_NAME)
        if ble_device is None:
            self.connected = False
            lookup = self.descriptor.address or COYOTE_NAME
            print(f"[coyote] device not found: lookup={lookup}")
            return

        self._loop = asyncio.get_running_loop()
        try:
            client = BleakClient(ble_device, disconnected_callback=self._on_disconnected)
            await client.connect()
        except Exception as error:  # noqa: BLE001
            self.connected = False
            print(f"[coyote] connect failed: {error}")
            return

        self._client = client
        try:
            await client.start_notify(CHAR_NOTIFY_UUID, self._on_notify)
            await client.start_notify(CHAR_BATTERY_UUID, self._on_battery)
        except Exception as error:  # noqa: BLE001
            print(f"[coyote] notify subscribe failed: {error}")

        await self._read_battery()
        self.connected = True
        self._muted = False
        # BF действует сразу и не имеет ответа: шлём после каждого переподключения,
        # иначе на устройстве останутся soft limits от прошлой сессии.
        await self._send_soft_limits()

    def _on_disconnected(self, client) -> None:
        self.connected = False
        self._ambient = {"A": None, "B": None}
        self._temp = {"A": None, "B": None}
        self._temp_base = {"A": None, "B": None}
        self._clear_live()
        self._cancel_pulse_task()

    async def stop(self) -> None:
        self._ambient = {"A": None, "B": None}
        self._temp = {"A": None, "B": None}
        self._temp_base = {"A": None, "B": None}
        self._clear_live()
        task, self._pulse_task = self._pulse_task, None
        if task is not None:
            task.cancel()
        client, self._client = self._client, None
        self.connected = False
        if client is None:
            return
        try:
            await client.disconnect()
        except Exception as error:  # noqa: BLE001
            print(f"[coyote] disconnect failed: {error}")


