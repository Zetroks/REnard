"""Проверка записи состояния: атомарность и фолбэк, если папка недоступна.

Запуск:  python tools/smoke_state.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

from engine import Engine  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


class FakeCoyote:
    def __init__(self) -> None:
        self.descriptor = SimpleNamespace(bluetooth_name="47L121000", address="AA:BB")
        self.soft_limit_a = 200
        self.soft_limit_b = 150
        self.freq_balance_a = 10
        self.freq_balance_b = 20
        self.int_balance_a = 30
        self.int_balance_b = 40
        self.connected = True

    def set_soft_limit(self, channel: str, value: int) -> None:
        if channel in ("A", "a"):
            self.soft_limit_a = value
        else:
            self.soft_limit_b = value


def main() -> int:
    work = ROOT / ".tmp_state"
    work.mkdir(exist_ok=True)
    fake_local = work / "localappdata"
    fake_local.mkdir(exist_ok=True)
    os.environ["LOCALAPPDATA"] = str(fake_local)
    os.environ["APPDATA"] = str(fake_local)

    primary = work / "device_state.json"
    primary.unlink(missing_ok=True)

    print("1) Обычная запись рядом с программой")
    engine = Engine()
    engine.state_path = primary
    engine._write_state({"hello": "world"})
    check("файл создан", primary.exists())
    check("state_path не менялся", engine.state_path == primary, str(engine.state_path))
    check("содержимое верное", json.loads(primary.read_text(encoding="utf-8")) == {"hello": "world"})
    check("временный файл убран", not (work / "device_state.json.tmp").exists())

    print("2) Чтение и обновление")
    engine._write_state({"hello": "world", "n": 2})
    check("перезапись атомарна", json.loads(primary.read_text(encoding="utf-8"))["n"] == 2)
    check("чтение возвращает словарь", engine._read_state()["n"] == 2)

    print("3) Основной путь недоступен -> фолбэк в профиль")
    blocked = Engine()
    blocked.state_path = ROOT / "main.py" / "device_state.json"  # под файлом — папку не создать
    blocked._write_state({"fallback": True})
    fallback = Path(fake_local) / "dg-lab-controller" / "device_state.json"
    check("переключился на фолбэк", blocked.state_path == fallback, str(blocked.state_path))
    check("файл фолбэка создан", fallback.exists())
    check("данные записаны", json.loads(fallback.read_text(encoding="utf-8")) == {"fallback": True})
    check("в логах есть сообщение", any("сохраняю в" in line for line in blocked.logs), str(blocked.logs[-3:]))
    check("нет сообщения об ошибке", not any("persist_devices failed" in line for line in blocked.logs))

    print("4) Soft limit сохраняется в файл")
    real = Engine()
    real.state_path = primary
    real.coyote = FakeCoyote()  # type: ignore[assignment]
    real.set_coyote_soft_limit("B", 133)
    saved = json.loads(primary.read_text(encoding="utf-8"))
    check("limits в файле", saved["coyote"]["limits"]["soft_limit_b"] == 133, str(saved.get("coyote")))
    check("ошибок нет", not any("persist_devices failed" in line for line in real.logs), str(real.logs[-3:]))

    print("5) Настройки применяются при подключении")
    fresh = Engine()
    fresh.state_path = primary
    fresh._load_saved_devices()
    device = SimpleNamespace(
        soft_limit_a=0, soft_limit_b=0,
        freq_balance_a=0, freq_balance_b=0,
        int_balance_a=0, int_balance_b=0,
    )
    fresh._apply_coyote_config(device)
    check("soft_limit_b прочитан", device.soft_limit_b == 133, str(device.soft_limit_b))

    import shutil

    shutil.rmtree(work, ignore_errors=True)

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
