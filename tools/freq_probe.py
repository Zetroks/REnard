"""Проверка, принимает ли Coyote частоты вне документированного диапазона (10…240).

Протокол V3 документирует частоту как сжатый период 10…240 (10 мс…1000 мс, то есть
100…1 Гц). Значения ниже 10 (например 5 = 5 мс = 200 Гц) спецификацией не описаны:
устройство может их принять, а может отбросить канал.

Скрипт шлёт постоянную волну с заданным значением частоты и печатает, сколько кадров
ушло. По ощущениям на устройстве видно, играет ли канал вообще.

Запуск:
    python tools/freq_probe.py                    # freq=5, level=5, 10 секунд
    python tools/freq_probe.py 10 5 10            # контроль: 10 = 100 Гц
    python tools/freq_probe.py 8 10 15            # 8 = 125 Гц

Осторожно: это реальный выход на электроды. Начинайте с малого уровня.
"""

from __future__ import annotations

import argparse
import asyncio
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

from engine import CoyoteDevice, DeviceDescriptor, Waveform  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser(description="Проверка частоты Coyote на железе")
    parser.add_argument("freq", nargs="?", type=int, default=5, help="значение частоты в B0 (5 = 200 Гц)")
    parser.add_argument("level", nargs="?", type=int, default=5, help="интенсивность канала A (0..200)")
    parser.add_argument("seconds", nargs="?", type=float, default=10.0, help="длительность, сек")
    args = parser.parse_args()

    if not 1 <= args.freq <= 240:
        print("freq должен быть 1..240")
        return 2
    level = max(0, min(200, args.level))
    period_ms = args.freq
    print(f"Частота в B0: {args.freq} → период {period_ms} мс → ~{1000 / period_ms:.0f} Гц")
    if args.freq < 10:
        print("ВНИМАНИЕ: ниже 10 — вне спецификации, канал может молчать")
    print(f"Уровень канала A: {level}, длительность: {args.seconds:.0f} с")
    print("Ищу Coyote 47L121000...")

    device = CoyoteDevice(DeviceDescriptor(kind="coyote", address="", bluetooth_name="47L121000"))
    await device.start()
    if not device.connected:
        print("Устройство не найдено или не подключилось")
        return 1

    try:
        print("Подключено, включаю волну")
        device.set_strength("A", level)
        wave = Waveform.constant(
            [args.freq] * 4, [60] * 4, name=f"probe-{args.freq}", extended=True
        )
        device.play_ambient(wave, "A")

        started = time.monotonic()
        last_seq = device.pulse_seq
        while time.monotonic() - started < args.seconds:
            await asyncio.sleep(1.0)
            sent = device.pulse_seq - last_seq
            last_seq = device.pulse_seq
            print(f"  {time.monotonic() - started:4.1f} с: кадров за секунду {sent}")
        print(f"Кадров всего: {device.pulse_seq}")
    finally:
        device.disable_output()
        await device.stop()
        print("Остановлено")

    print()
    print("Если канал ощущался — устройство приняло частоту.")
    print("Если тишина при ненулевом уровне — значение вне диапазона отброшено.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
