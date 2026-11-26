"""Оффлайн-проверка слоя PawPrint без реального железа.

Подменяет bleak-клиент заглушкой и проверяет:
  1. какие ровно байты уходят в 0x150A при подключении (no-trigger + D0);
  2. что D0-уведомление превращается в RawFrame со всеми полями;
  3. что события 0x5A / 0x5B / 0x5C превращаются в DeviceEvent.

Запуск:  python tools/smoke_pawprints.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):  # читаемый вывод в консоли Windows
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# Локальная копия SDK (если пакет не установлен глобально).
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

import dg_lab_devices.base as sdk_base  # noqa: E402
from dg_lab_devices.common import CHAR_NOTIFY  # noqa: E402

from engine.device import DeviceDescriptor, PawPrintDevice, _pawprint_indicator_color  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


class FakeClient:
    """Минимальная замена bleak.BleakClient."""

    instances: list["FakeClient"] = []

    def __init__(self, address, *args, **kwargs):
        self.address = address
        self.is_connected = False
        self.writes: list[bytes] = []
        self.notify_handlers: dict[str, object] = {}
        FakeClient.instances.append(self)

    async def connect(self) -> None:
        self.is_connected = True

    async def disconnect(self) -> None:
        self.is_connected = False

    async def start_notify(self, char, handler) -> None:
        self.notify_handlers[str(char)] = handler

    async def read_gatt_char(self, char):
        return b"\x64"

    async def write_gatt_char(self, char, data, response: bool = False) -> None:
        self.writes.append(bytes(data))

    async def notify(self, payload: bytes) -> None:
        handler = self.notify_handlers[str(CHAR_NOTIFY)]
        await handler(None, bytearray(payload))


async def main() -> int:
    sdk_base.BleakClient = FakeClient

    descriptor = DeviceDescriptor(
        kind="pawprint",
        address="AA:BB:CC:DD:EE:FF",
        bluetooth_name="47L120300",
        key="pawprint-1",
    )
    device = PawPrintDevice("pawprint-1", descriptor)
    frames = []
    events = []
    device.on_raw(frames.append)
    device.on_event(events.append)

    print("0) Цвет основного индикатора на устройство")
    check("pawprint-1 -> 1", _pawprint_indicator_color("pawprint-1") == 1)
    check("pawprint-2 -> 2", _pawprint_indicator_color("pawprint-2") == 2)
    check("pawprint-6 -> 6", _pawprint_indicator_color("pawprint-6") == 6)
    check("pawprint-7 -> 1 (по кругу)", _pawprint_indicator_color("pawprint-7") == 1)
    check("без номера -> 1", _pawprint_indicator_color("paw") == 1)

    print("1) Подключение и команды")
    await device.start()
    check("connected == True", device.connected is True)
    client = FakeClient.instances[-1]
    check("использован адрес из дескриптора", client.address == "AA:BB:CC:DD:EE:FF", client.address)
    check("отправлено ровно 2 команды", len(client.writes) == 2, f"got {len(client.writes)}")
    if len(client.writes) >= 2:
        no_trigger, d0 = client.writes[0], client.writes[1]
        check("no-trigger: 50 01 00 + 14x00", no_trigger == bytes([0x50, 0x01, 0x00]) + bytes(14),
              no_trigger.hex().upper())
        check("D0: 50 01 D0 01 + 13x00", d0 == bytes([0x50, 0x01, 0xD0, 0x01]) + bytes(13),
              d0.hex().upper())
        check("D0-команда 17 байт", len(d0) == 17, f"{len(d0)} bytes")

    print("1b) Диоды PawPrint")
    device.set_led(0x02)
    device.set_led_blink(0x01, 0x04, 0x02)
    await asyncio.sleep(0.05)
    check(
        "постоянный цвет: 70 02",
        client.writes[-2] == bytes([0x70, 0x02]),
        client.writes[-2].hex().upper(),
    )
    check(
        "мигание: 70 01 04 02",
        client.writes[-1] == bytes([0x70, 0x01, 0x04, 0x02]),
        client.writes[-1].hex().upper(),
    )

    print("2) D0 raw-кадр -> RawFrame")
    await client.notify(bytes([0xD0, 0x05, 0x11, 0x01, 0x30, 0x10, 0x20, 0x30, 0x7F]))
    check("кадр разобран", len(frames) == 1, f"got {len(frames)}")
    if frames:
        frame = frames[0]
        check("color=5", frame.color == 5, str(frame.color))
        check("sequence=0x11", frame.sequence == 0x11, str(frame.sequence))
        check("button_pressed=True", frame.button_pressed is True)
        check("acceleration=0x30", frame.acceleration == 0x30)
        check("angle_x/y/z", (frame.angle_x, frame.angle_y, frame.angle_z) == (0x10, 0x20, 0x30))
        check("external_voltage=0x7F", frame.external_voltage == 0x7F)
    check("frame_count == 1", device.frame_count == 1)
    check("raw_frame сохранён", device.raw_frame is frames[0])

    print("2b) Углы знаковые (int8)")
    await client.notify(bytes([0xD0, 0x05, 0x12, 0x00, 0x00, 0xF0, 0x80, 0x7F, 0x00]))
    check("второй кадр", len(frames) == 2, f"got {len(frames)}")
    if len(frames) == 2:
        signed = frames[1]
        check("0xF0 -> -16", signed.angle_x == -16, str(signed.angle_x))
        check("0x80 -> -128", signed.angle_y == -128, str(signed.angle_y))
        check("0x7F -> 127", signed.angle_z == 127, str(signed.angle_z))
    check("frame_count == 2", device.frame_count == 2)

    print("3) События триггеров")
    await client.notify(bytes([0x51, 0x01, 0x03, 0x56]))  # статус: цвет, тип, батарея
    check("battery=0x56", device.battery == 0x56, str(device.battery))
    await client.notify(bytes([0x5A, 0x01, 0x07, 0x50]))
    await client.notify(bytes([0x5C, 0x01, 0x07, 0x20]))
    await client.notify(bytes([0x5B, 0x01, 0x07]))
    kinds = [(e.kind, e.event_id, e.param) for e in events]
    check(
        "activate / param_change / deactivate",
        kinds == [("activate", 7, 0x50), ("param_change", 7, 0x20), ("deactivate", 7, 0)],
        str(kinds),
    )
    check("событие дошло до подписчика", len(events) == 3)

    print("4) Жизненный цикл")
    await device.start()  # повторный вызов не должен создавать новый клиент
    check("повторный start() ничего не делает", len(FakeClient.instances) == 1)
    await device.stop()
    check("after stop: connected == False", device.connected is False)

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
