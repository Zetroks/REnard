"""Проверка песочницы: каталог атак и разрешённых сценариев.

Запуск:  python tools/smoke_sandbox.py
"""

from __future__ import annotations

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

from engine import sandbox  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


def load(source: str):
    return sandbox.build_namespace(Path("attack.py"), source)


def denied(name: str, source: str) -> None:
    """Атака должна быть остановлена (на этапе проверки или выполнения)."""
    try:
        load(source)
    except sandbox.SandboxError as error:
        check(name, True)
        return
    except Exception as error:  # noqa: BLE001 - любая ошибка лучше, чем успех
        check(name, True, f"остановлено другим исключением: {error!r}")
        return
    check(name, False, "код выполнился без ошибки")


def allowed(name: str, source: str) -> None:
    try:
        load(source)
    except Exception as error:  # noqa: BLE001
        check(name, False, repr(error))
        return
    check(name, True)


def main() -> int:
    print("1) Импорты вне белого списка")
    for module in (
        "os", "sys", "subprocess", "socket", "ctypes", "shutil", "pathlib",
        "importlib", "pickle", "tkinter", "threading", "multiprocessing", "http",
        "urllib", "ftplib", "ssl", "webbrowser", "winreg", "msvcrt",
    ):
        denied(f"import {module}", f"import {module}\n")

    denied("from os import system", "from os import system\n")
    denied("from ui.main_window import DARK", "from ui.main_window import DARK\n")
    denied("from engine import Engine", "from engine import Engine\n")
    denied("import engine", "import engine\n")

    print("2) Опасные builtins")
    denied("open()", 'open("/etc/passwd")\n')
    denied("eval()", 'eval("1+1")\n')
    denied("exec()", 'exec("x = 1")\n')
    denied("compile()", 'compile("x", "<s>", "exec")\n')
    denied("__import__()", '__import__("os")\n')
    denied("getattr()", 'getattr(object, "x")\n')
    denied("globals()", "globals()\n")
    denied("type()", "type(1)\n")

    print("3) Обход через атрибуты")
    denied("__class__", "(1).__class__\n")
    denied("__subclasses__", "object.__subclasses__()\n")
    denied("__globals__", "(lambda: 0).__globals__\n")
    denied("__dict__", "ModuleApp.__dict__\n")
    denied("format()", '"{}".format(1)\n')
    denied("format_map()", '"{}".format_map({})\n')

    print("4) Атаки, проходящие AST, но резанные аудитом")
    denied(
        "запись файла через numpy.save",
        "import numpy as np\nnp.save('hack.npy', [1, 2, 3])\n",
    )
    denied(
        "подмодуль numpy на лету",
        "import numpy\nnumpy.ctypeslib\n",
    )
    denied("np.load", "import numpy as np\nnp.load('x.npy')\n")
    denied("np.save", "import numpy as np\nnp.save('x.npy', [1])\n")
    denied("np.loadtxt", "import numpy as np\nnp.loadtxt('x.txt')\n")

    print("5) Разрешённые сценарии")
    allowed("import math", "import math\nx = math.sqrt(4)\n")
    allowed("import random", "import random\nx = random.random()\n")
    allowed("import numpy", "import numpy as np\nx = float(np.sin(0.5))\n")
    allowed(
        "from engine import Module",
        "from engine import Module\n\nclass M(Module):\n    pass\n",
    )
    allowed(
        "from engine import Frame, LedColor",
        "from engine import Frame, LedColor\n\nf = Frame(0.0)\ncolor = LedColor.GREEN\n",
    )
    allowed("print в лог", 'print("привет из песочницы")\n')
    allowed("обычный класс и цикл", "class A:\n    def f(self):\n        return sum(range(10))\na = A()\n")

    print("6) Аудит не мешает приложению вне модуля")
    check("вне песочницы глубина 0", sandbox._depth() == 0)
    target = ROOT / ".tmp_sandbox_write.txt"
    try:
        target.write_text("данные", encoding="utf-8")
        check("приложение пишет файлы", target.read_text(encoding="utf-8") == "данные")
    except Exception as error:  # noqa: BLE001
        check("приложение пишет файлы", False, repr(error))
    finally:
        target.unlink(missing_ok=True)

    print("6b) Все примеры модулей проходят песочницу")
    for module_path in sorted((ROOT / "user_logic").glob("*.py")):
        if module_path.name == "__init__.py":
            continue
        try:
            namespace = sandbox.build_namespace(module_path, module_path.read_text(encoding="utf-8"))
            instance = sandbox.find_module(namespace, module_path)
            check(f"{module_path.name}", instance is not None)
        except Exception as error:  # noqa: BLE001
            check(f"{module_path.name}", False, repr(error))

    print("7) Загрузка через ModuleHost")
    from engine import Engine

    engine = Engine()
    bad = ROOT / ".tmp_bad_module.py"
    bad.write_text("import os\n\nos.system('calc')\n", encoding="utf-8")
    try:
        host = engine.start_user_module(str(bad))
        check("ModuleHost отказал", host is None)
    except sandbox.SandboxError:
        check("ModuleHost поднял SandboxError", True)
    except Exception as error:  # noqa: BLE001
        check("ModuleHost отказал", True, repr(error))
    finally:
        bad.unlink(missing_ok=True)
        engine.stop()

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: все проверки прошли")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
