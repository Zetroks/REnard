"""DG-LAB Custom Controller — точка входа."""

import sys
from pathlib import Path

# Если пакет dg_lab_devices не установлен глобально, берём локальную копию SDK.
# append, а не insert: установленный пакет всегда имеет приоритет.
_vendor = Path(__file__).resolve().parent / "_vendor"
if _vendor.is_dir():
    sys.path.append(str(_vendor))

from engine import Engine, logbus  # noqa: E402
from ui.main_window import DGMainWindow  # noqa: E402


def main() -> None:
    # В exe без консоли sys.stdout/sys.stderr равны None. Шина лога это переживает,
    # а всё напечатанное видно в панели «Лог».
    logbus.install()

    engine = Engine()
    app = DGMainWindow(engine)
    # Загружаем сохранённые устройства, но НЕ подключаемся автоматически при старте.
    # Подключение произойдёт по кнопке "Подключить" или в цикле reconnect_if_needed.
    engine._load_saved_devices()
    app.mainloop()


if __name__ == "__main__":
    main()
