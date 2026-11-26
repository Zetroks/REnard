"""Проверка волн: загрузка, проигрывание, ambient в цикле и temp один раз.

Запуск:  python tools/smoke_waveform.py
"""

from __future__ import annotations

import asyncio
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

import bleak  # noqa: E402

from engine import CoyoteDevice, DeviceDescriptor, WaveFrame, WavePlayer, Waveform  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


class FakeClient:
    def __init__(self, address, *args, **kwargs):
        self.address = getattr(address, "address", address)
        self.is_connected = False
        self.writes: list[bytes] = []
        self.handlers: dict[str, object] = {}

    async def connect(self) -> None:
        self.is_connected = True

    async def disconnect(self) -> None:
        self.is_connected = False

    async def start_notify(self, char, handler) -> None:
        self.handlers[str(char)] = handler

    async def read_gatt_char(self, char):
        return b"\x64"

    async def write_gatt_char(self, char, data, response: bool = False) -> None:
        self.writes.append(bytes(data))


def b0_frames(client: FakeClient) -> list[bytes]:
    return [w for w in client.writes if w[0] == 0xB0]


async def device_checks() -> None:
    bleak.BleakClient = FakeClient
    device = CoyoteDevice(
        DeviceDescriptor(kind="coyote", address="AA:BB:CC:DD:EE:01", bluetooth_name="47L121000")
    )
    await device.start(ble_device=SimpleNamespace(address="AA:BB:CC:DD:EE:01"))
    client = device._client
    assert client is not None and isinstance(client, FakeClient)

    print("4) Ambient играет в цикле")
    device.play_ambient(Waveform.constant([10, 10, 10, 10], [50, 50, 50, 50]), "A")
    await asyncio.sleep(0.35)
    frames = b0_frames(client)
    check("кадры идут", len(frames) >= 2, str(len(frames)))
    if frames:
        check("A int = 50", list(frames[-1][8:12]) == [50] * 4, str(list(frames[-1][8:12])))
        check("B молчит", list(frames[-1][16:20]) == [101] * 4)

    print("4b) Каналы независимы")
    device.play_ambient(Waveform.constant([20] * 4, [70] * 4), "B")
    await asyncio.sleep(0.3)
    last = b0_frames(client)[-1]
    check("A остался 50", list(last[8:12]) == [50] * 4, str(list(last[8:12])))
    check("B = 70", list(last[16:20]) == [70] * 4, str(list(last[16:20])))
    check(
        "is_ambient_playing A и B",
        device.is_ambient_playing("A") and device.is_ambient_playing("B"),
    )

    device.play_ambient(None, "B")
    await asyncio.sleep(0.3)
    last = b0_frames(client)[-1]
    check("B снят -> тишина", list(last[16:20]) == [101] * 4, str(list(last[16:20])))
    check("A не тронут", list(last[8:12]) == [50] * 4, str(list(last[8:12])))
    check("is_ambient_playing B = False", device.is_ambient_playing("B") is False)

    print("5) Temp играет один раз и возвращает ambient")
    temp = Waveform(
        "Temp",
        [WaveFrame((20, 20, 20, 20), (90, 90, 90, 90))] * 2,  # 2 кадра = 200 мс
        loop=False,
    )
    device.play_temp(temp, "A")
    await asyncio.sleep(0.15)
    temp_frames = [f for f in b0_frames(client) if list(f[8:12]) == [90] * 4]
    check("temp-кадры появились", len(temp_frames) >= 1, str(len(temp_frames)))

    await asyncio.sleep(0.5)
    last = b0_frames(client)[-1]
    check("после temp снова ambient", list(last[8:12]) == [50] * 4, str(list(last[8:12])))
    check("temp снят", device._temp["A"] is None)

    print("5b) Temp меняет интенсивность на время")
    device.set_strength("A", 20)
    await asyncio.sleep(0.15)
    device.play_temp(temp, "A", intensity_delta=30)
    await asyncio.sleep(0.05)
    check("уровень поднят до 50", device.intensity_a == 50, str(device.intensity_a))
    check("is_temp_playing", device.is_temp_playing("A") is True)
    await asyncio.sleep(0.5)
    check("уровень вернулся к 20", device.intensity_a == 20, str(device.intensity_a))
    check("temp закончился", device.is_temp_playing("A") is False)

    print("5d) Живая очередь кадров")
    device.stop_pulses()
    await asyncio.sleep(0.2)
    check("очередь пуста", device.pending_frames("A") == 0)
    device.append_waveform([20] * 4, [70] * 4, "A")
    device.append_waveform([40] * 4, [80] * 4, "A")
    check("два кадра в очереди", device.pending_frames("A") == 2, str(device.pending_frames("A")))

    # Подсказка не должна вычитывать очередь: это делает только цикл.
    before_pending = device.pending_frames("A")
    device._pulse_fields()
    device._pulse_fields()
    check("_pulse_fields не трогает очередь", device.pending_frames("A") == before_pending)

    await asyncio.sleep(0.35)
    played = [f for f in b0_frames(client) if list(f[8:12]) in ([70] * 4, [80] * 4)]
    freqs_played = [list(f[4:8]) for f in played]
    check("кадры ушли по порядку", freqs_played[:2] == [[20, 20, 20, 20], [40, 40, 40, 40]],
          str(freqs_played[:3]))
    check("очередь опустела", device.pending_frames("A") == 0, str(device.pending_frames("A")))
    await asyncio.sleep(0.2)
    last = b0_frames(client)[-1]
    check("после очереди — тишина", list(last[8:12]) == [101] * 4, str(list(last[8:12])))

    device.append_waveform([20] * 4, [70] * 4, "A")
    check("append снова поднял цикл", device.pending_frames("A") == 1)

    print("5c) Панель может слать частоту вне спецификации")
    device.stop_pulses()
    await asyncio.sleep(0.2)
    device.start_pulse_stream("A", [5, 5, 5, 5], [50, 50, 50, 50])
    await asyncio.sleep(0.25)
    last = b0_frames(client)[-1]
    check("freq 5 уходит как есть", list(last[4:8]) == [5, 5, 5, 5], str(list(last[4:8])))
    device.stop_pulses()
    await asyncio.sleep(0.2)

    print("6) Stop pulses гасит и останавливает поток")
    device.stop_pulses()
    await asyncio.sleep(0.3)
    last = b0_frames(client)[-1]
    check("последний кадр — тишина", list(last[8:12]) == [101] * 4, str(list(last[8:12])))
    before = len(b0_frames(client))
    await asyncio.sleep(0.3)
    check("кадры прекратились", len(b0_frames(client)) == before, f"{before} -> {len(b0_frames(client))}")

    await device.stop()


def main() -> int:
    print("1) Загрузка файлов")
    breathing = Waveform.load(ROOT / "waves" / "breathing.json")
    beep = Waveform.load(ROOT / "waves" / "beep.json")
    tide = Waveform.load(ROOT / "waves" / "tide.json")
    check("Breathing 12 кадров", len(breathing) == 12, str(len(breathing)))
    check("Breathing в цикле", breathing.loop is True)
    check("Beep 6 кадров", len(beep) == 6, str(len(beep)))
    check("Tide 22 кадра", len(tide) == 22, str(len(tide)))
    check("кадр = 4 пары", len(breathing.frames[0].freqs) == 4 and len(breathing.frames[0].ints) == 4)

    print("2) Значения зажимаются")
    bad = Waveform(
        "bad",
        [WaveFrame((1, 300, 10, 240), (-5, 500, 0, 100))],
    )
    check("конструктор не чистит", bad.frames[0].freqs[0] == 1)
    from engine.waveform import clean_freq, clean_int

    check("частота 1 -> 10", clean_freq(1) == 10)
    check("частота 300 -> 240", clean_freq(300) == 240)
    check("расширенный режим: 1 -> 1", clean_freq(1, 1) == 1)
    check("интенсивность -5 -> 0", clean_int(-5) == 0)
    check("интенсивность 500 -> 100", clean_int(500) == 100)

    print("2b) Расширенный диапазон частот")
    strict = Waveform.constant([5] * 4, [50] * 4)
    check("без extended 5 зажимается до 10", strict.frames[0].freqs == (10, 10, 10, 10),
          str(strict.frames[0].freqs))
    wide = Waveform.constant([5] * 4, [50] * 4, extended=True)
    check("с extended 5 сохраняется", wide.frames[0].freqs == (5, 5, 5, 5),
          str(wide.frames[0].freqs))

    extended_file = ROOT / ".tmp_wave_extended.json"
    extended_file.write_text(
        '{"name": "Fast", "extended": true, "frames": [{"freq": [5, 5, 5, 5], "int": [40, 40, 40, 40]}]}',
        encoding="utf-8",
    )
    try:
        loaded = Waveform.load(extended_file)
        check("JSON с extended", loaded.frames[0].freqs == (5, 5, 5, 5), str(loaded.frames[0].freqs))
        check("флаг запомнен", loaded.extended is True)
    finally:
        extended_file.unlink(missing_ok=True)

    print("3) WavePlayer: цикл и одноразовый")
    loop_player = WavePlayer(beep, loop=True, started_ms=0.0)
    check("t=0 -> кадр 0", loop_player.frame_at(0) is beep.frames[0])
    check("t=150 -> кадр 1", loop_player.frame_at(150) is beep.frames[1])
    check("t=650 -> снова кадр 0", loop_player.frame_at(650) is beep.frames[0])
    check("цикл не заканчивается", loop_player.finished is False)

    once = WavePlayer(beep, loop=False, started_ms=0.0)
    check("t=150 -> кадр 1", once.frame_at(150) is beep.frames[1])
    check("t=650 -> None", once.frame_at(650) is None)
    check("помечен завершённым", once.finished is True)

    asyncio.run(device_checks())

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
