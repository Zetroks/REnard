"""Интеграционная проверка Engine: скан -> подключение Coyote + PawPrint.

Подменяет bleak-сканер и BLE-клиент заглушками, поэтому железо не нужно.
Запуск:  python tools/smoke_engine.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

import bleak  # noqa: E402
import dg_lab_devices.base as sdk_base  # noqa: E402
from dg_lab_devices.common import CHAR_NOTIFY  # noqa: E402

from engine import Engine  # noqa: E402
from engine.device import CHAR_BATTERY_UUID, CHAR_NOTIFY_UUID, CHAR_WRITE_UUID  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


COYOTE_ADDR = "C0:FF:EE:00:00:01"
PAWPRINT_ADDR = "18:25:21:07:46:C0"


class FakeDevice:
    def __init__(self, name: str, address: str) -> None:
        self.name = name
        self.address = address


class FakeScanner:
    calls = 0

    @staticmethod
    async def discover(*args, **kwargs):
        FakeScanner.calls += 1
        return [
            FakeDevice("47L121000", COYOTE_ADDR),
            FakeDevice("47L120300", PAWPRINT_ADDR),
            FakeDevice("SomeOther", "AA:AA:AA:AA:AA:AA"),
        ]


class FakeClient:
    """Общий клиент для Coyote и PawPrint: пишет в один список, отдаёт уведомления."""

    instances: list["FakeClient"] = []

    def __init__(self, address, *args, **kwargs):
        self.address = getattr(address, "address", address)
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
        return b"\x64" if str(char) == str(CHAR_BATTERY_UUID) else b"\x00"

    async def write_gatt_char(self, char, data, response: bool = False) -> None:
        self.writes.append(bytes(data))

    async def notify(self, payload: bytes) -> None:
        handler = self.notify_handlers[str(CHAR_NOTIFY_UUID)]
        result = handler(None, bytearray(payload))
        if asyncio.iscoroutine(result):
            await result


def wait_until(predicate, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def client_for(address: str) -> FakeClient | None:
    for client in reversed(FakeClient.instances):
        if client.address == address:
            return client
    return None


def main() -> int:
    bleak.BleakScanner = FakeScanner
    bleak.BleakClient = FakeClient
    sdk_base.BleakClient = FakeClient

    state_file = ROOT / ".smoke_state.json"
    state_file.unlink(missing_ok=True)

    engine = Engine()
    engine.state_path = state_file
    try:
        print("1) Скан и подключение обоих устройств")
        engine.start_connect()
        connected = wait_until(
            lambda: engine.coyote is not None
            and engine.coyote.connected
            and engine.get_pawprint("pawprint-1") is not None
            and engine.get_pawprint("pawprint-1").connected
        )
        check("подключено 2 устройства", connected, f"{engine.connected_devices}")
        check("coyote создан", engine.coyote is not None)

        print("2) Coyote: BF (soft limits) сразу после коннекта")
        coyote_client = client_for(COYOTE_ADDR)
        check("клиент coyote найден", coyote_client is not None)
        if coyote_client is not None:
            bf = coyote_client.writes[0] if coyote_client.writes else b""
            check("первая команда = BF", bool(bf) and bf[0] == 0xBF, bf.hex().upper())
            check("BF длиной 7 байт", len(bf) == 7, f"{len(bf)}")
            check("soft limits 200/200", bf[1:3] == bytes([200, 200]), bf[1:3].hex().upper())
        check("батарея прочитана", engine.coyote.battery == 0x64, str(engine.coyote.battery))

        print("3) Coyote: установка интенсивности -> B0")
        if coyote_client is not None:
            before = len(coyote_client.writes)
            engine.set_coyote_strength("A", 25)
            got = wait_until(lambda: len(coyote_client.writes) > before, 3.0)
            check("B0 отправлен", got)
            if got:
                b0 = coyote_client.writes[-1]
                check("заголовок 0xB0", b0[0] == 0xB0, b0.hex().upper())
                check("B0 длиной 20 байт", len(b0) == 20, f"{len(b0)}")
                check("режим A=SET (0b11), B=KEEP", (b0[1] & 0x0F) == 0b1100, f"{b0[1] & 0x0F:04b}")
                check("значение A = 25", b0[2] == 25, str(b0[2]))
                check("номер последовательности ненулевой", (b0[1] >> 4) != 0, str(b0[1] >> 4))

        print("4) Coyote: ответ B1 обновляет интенсивности")
        if coyote_client is not None:
            asyncio.run_coroutine_threadsafe(
                coyote_client.notify(bytes([0xB1, 0x01, 0x21, 0x33])),
                engine._loop,
            ).result(timeout=5)
            got = wait_until(lambda: engine.coyote.intensity_a == 0x21 and engine.coyote.intensity_b == 0x33, 3.0)
            check("intensity A/B из B1", got, f"{engine.coyote.intensity_a}/{engine.coyote.intensity_b}")

        print("5) PawPrint: no-trigger + D0")
        paw_client = client_for(PAWPRINT_ADDR)
        check("клиент pawprint найден", paw_client is not None)
        if paw_client is not None:
            check("2 команды", len(paw_client.writes) == 2, str(len(paw_client.writes)))
            if len(paw_client.writes) == 2:
                check(
                    "D0 = 50 01 D0 01 + 13x00",
                    paw_client.writes[1] == bytes([0x50, 0x01, 0xD0, 0x01]) + bytes(13),
                    paw_client.writes[1].hex().upper(),
                )
            asyncio.run_coroutine_threadsafe(
                paw_client.notify(bytes([0xD0, 0x02, 0x2A, 0x01, 0x11, 0x22, 0x33, 0x44, 0x55])),
                engine._loop,
            ).result(timeout=5)
            paw = engine.get_pawprint("pawprint-1")
            got = wait_until(lambda: paw is not None and paw.frame_count >= 1, 3.0)
            check("кадр дошёл", got)
            if paw is not None and paw.raw_frame is not None:
                frame = paw.raw_frame
                check(
                    "цвет/seq/кнопка",
                    (frame.color, frame.sequence, frame.button_pressed) == (2, 0x2A, True),
                )
                check("углы 0x22/0x33/0x44", (frame.angle_x, frame.angle_y, frame.angle_z) == (0x22, 0x33, 0x44))
                check("voltage=0x55", frame.external_voltage == 0x55)

        print("6) Повторный авто-скан не нужен, пока всё подключено")
        scans_before = FakeScanner.calls
        engine.reconnect_if_needed()
        time.sleep(0.5)
        check("лишнего скана нет", FakeScanner.calls == scans_before, f"{scans_before} -> {FakeScanner.calls}")

        print("7) Отвал устройства запускает авто-поиск")
        engine.coyote._on_disconnected(None)
        engine.reconnect_if_needed()
        check("скан запущен", wait_until(lambda: FakeScanner.calls > scans_before, 5.0))
        check(
            "coyote переподключён",
            wait_until(lambda: engine.coyote is not None and engine.coyote.connected, 5.0),
        )

        coyote_client = client_for(COYOTE_ADDR)
        check("клиент после переподключения", coyote_client is not None)

        print("8) Колесо: B1 с seq=0 меняет интенсивность и будит UI")
        engine.drain_state()
        asyncio.run_coroutine_threadsafe(
            coyote_client.notify(bytes([0xB1, 0x00, 0x2C, 0x1E])), engine._loop
        ).result(timeout=5)
        got = wait_until(
            lambda: (engine.coyote.intensity_a, engine.coyote.intensity_b) == (0x2C, 0x1E), 3.0
        )
        check("интенсивность из колеса", got, f"{engine.coyote.intensity_a}/{engine.coyote.intensity_b}")
        check("UI получил уведомление", engine.drain_state())

        print("9) Поток импульсов: B0 каждые 100 мс")
        before = len(coyote_client.writes)
        engine.start_coyote_pulse("A", [10, 20, 30, 40], [10, 20, 30, 40])
        got = wait_until(lambda: len(coyote_client.writes) >= before + 3, 3.0)
        check("поток идёт", got, str(len(coyote_client.writes) - before))
        frames = [w for w in coyote_client.writes[before:] if w[0] == 0xB0]
        check("есть B0-кадры", len(frames) >= 3, str(len(frames)))
        if frames:
            frame = frames[-1]
            check("A freq = 10,20,30,40", list(frame[4:8]) == [10, 20, 30, 40], str(list(frame[4:8])))
            check("A int = 10,20,30,40", list(frame[8:12]) == [10, 20, 30, 40], str(list(frame[8:12])))
            check("B молчит (101)", list(frame[16:20]) == [101] * 4, str(list(frame[16:20])))
            check("seq=0 в потоке", (frame[1] >> 4) == 0, str(frame[1] >> 4))

        print("10) Стоп потока")
        engine.stop_coyote_pulse()
        time.sleep(0.4)
        after = len(coyote_client.writes)
        time.sleep(0.5)
        check("поток прекратился", len(coyote_client.writes) == after, f"{after} -> {len(coyote_client.writes)}")
        check("последний кадр — тишина", list(coyote_client.writes[-1][16:20]) == [101] * 4)

        print("11) STOP: интенсивность 0/0 и тишина")
        before = len(coyote_client.writes)
        engine.disable_coyote_output()
        got = wait_until(lambda: len(coyote_client.writes) > before, 3.0)
        check("STOP отправлен", got)
        if got:
            stop = coyote_client.writes[-1]
            check("значения 0/0", (stop[2], stop[3]) == (0, 0), f"{stop[2]}/{stop[3]}")
            check("режим SET|SET", (stop[1] & 0x0F) == 0b1111, f"{stop[1] & 0x0F:04b}")
            check("импульсы в тишине", list(stop[16:20]) == [101] * 4)
        check(
            "локальная интенсивность 0",
            (engine.coyote.intensity_a, engine.coyote.intensity_b) == (0, 0),
        )

        print("12) Балансы: BF и сохранение в device_state")
        before = len(coyote_client.writes)
        engine.set_coyote_balance("freq", "A", 77)
        got = wait_until(lambda: len(coyote_client.writes) > before, 3.0)
        check("BF отправлен", got)
        if got:
            bf = coyote_client.writes[-1]
            check("заголовок BF", bf[0] == 0xBF, bf.hex().upper())
            check("freq bal A = 77", bf[3] == 77, str(bf[3]))
        saved = json.loads(state_file.read_text(encoding="utf-8"))
        check(
            "баланс сохранён в файл",
            saved["coyote"]["limits"]["freq_balance_a"] == 77,
            str(saved.get("coyote", {}).get("limits")),
        )
    finally:
        if engine.coyote is not None:
            asyncio.run_coroutine_threadsafe(engine.coyote.stop(), engine._loop).result(timeout=5)
        for dev in list(engine.pawprints.values()):
            asyncio.run_coroutine_threadsafe(dev.stop(), engine._loop).result(timeout=5)
        state_file.unlink(missing_ok=True)

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
