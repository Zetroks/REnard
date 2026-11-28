"""Песочница пользовательских модулей.

Слои защиты:
  1. Белый список импортов: math/random/json/numpy/... плюс прокси `engine`
     (только Module, Frame, Waveform, WaveFrame, FrameQueue, LedColor и
     математические помощники из engine.mathx).
  2. Урезанные builtins: нет open, eval, exec, compile, getattr, setattr, vars,
     globals, locals, dir, type, input.
  3. Проверка AST: запрещены dunder-атрибуты, `.format`, опасные имена.
  4. Аудит-хук (PEP 578): пока выполняется код модуля, запрещены os.*, subprocess.*,
     socket.*, ctypes.*, shutil.*, pickle.*, winreg.*, exec/compile и запись в файлы.

Границы: это изоляция в одном процессе. Она закрывает перечисленные каналы, но
полную гарантию даёт только отдельный процесс с ограниченным токеном Windows —
план в docs/sandbox.md.
"""

from __future__ import annotations

import ast
import builtins
import contextlib
import functools
import sys
import threading
import types
from pathlib import Path
from typing import Callable, Optional

# ---------------------------------------------------------------- что разрешено
ALLOWED_IMPORTS = {
    "math",
    "cmath",
    "random",
    "json",
    "re",
    "time",
    "statistics",
    "itertools",
    "functools",
    "collections",
    "dataclasses",
    "typing",
    "enum",
    "string",
    "numbers",
    "decimal",
    "fractions",
    "operator",
    "heapq",
    "bisect",
    "numpy",
}

ENGINE_EXPORTS = (
    "Module",
    "Frame",
    "Waveform",
    "WaveFrame",
    "FrameQueue",
    "LedColor",
    "Vec2",
    "Vec3",
    "clamp",
    "lerp",
    "lerp_clamped",
    "inverse_lerp",
    "map_range",
    "smoothstep",
)

FORBIDDEN_ATTRS = {
    "__class__",
    "__subclasses__",
    "__globals__",
    "__code__",
    "__closure__",
    "__builtins__",
    "__dict__",
    "__mro__",
    "__bases__",
    "__base__",
    "__getattribute__",
    "__getattr__",
    "__setattr__",
    "__delattr__",
    "__reduce__",
    "__reduce_ex__",
    "__init_subclass__",
    "__set_name__",
    "__loader__",
    "__spec__",
    "__import__",
    "__func__",
    "__self__",
    "__module__",
    "format",
    "format_map",
}

FORBIDDEN_NAMES = {
    "open",
    "eval",
    "exec",
    "compile",
    "__import__",
    "getattr",
    "setattr",
    "delattr",
    "vars",
    "globals",
    "locals",
    "dir",
    "type",
    "input",
    "breakpoint",
    "memoryview",
    "help",
    "exit",
    "quit",
}

FORBIDDEN_NUMPY_ATTRS = {
    "load",
    "save",
    "savez",
    "savez_compressed",
    "loadtxt",
    "savetxt",
    "fromfile",
    "tofile",
    "memmap",
    "genfromtxt",
    "ctypeslib",
}

DENY_EVENT_PREFIXES = (
    "os.",
    "subprocess.",
    "socket.",
    "ctypes.",
    "shutil.",
    "pickle.",
    "winreg.",
    "msvcrt.",
    "resource.",
    "pty.",
    "fcntl.",
    "sys.setprofile",
    "sys.settrace",
    "sys._getframe",
    "sys.addaudithook",
    "builtins.input",
    "_thread.start_new_thread",
)

DENY_EVENTS = {"os.system", "os.exec", "os.spawn"}


class SandboxError(PermissionError):
    """Модуль нарушил правила песочницы."""


# ------------------------------------------------------------------- состояние
_local = threading.local()


def _depth() -> int:
    return getattr(_local, "depth", 0)


@contextlib.contextmanager
def active():
    """Включает песочницу на время выполнения кода модуля (в текущем потоке)."""
    depth = _depth()
    _local.depth = depth + 1
    try:
        yield
    finally:
        _local.depth = depth


@contextlib.contextmanager
def trusted():
    """Временно выключает песочницу: код движка по просьбе модуля (чтение волн и т.п.)."""
    depth = _depth()
    _local.depth = 0
    try:
        yield
    finally:
        _local.depth = depth


def guard(function):
    """Оборачивает колбэк модуля (например, кнопку в его окне) в песочницу."""
    if function is None or getattr(function, "_sandbox_guarded", False):
        return function

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        with active():
            return function(*args, **kwargs)

    wrapper._sandbox_guarded = True  # type: ignore[attr-defined]
    return wrapper


# ---------------------------------------------------------------- аудит-хук
def _audit(event: str, args) -> None:
    if not _depth():
        return
    if event in DENY_EVENTS or event.startswith(DENY_EVENT_PREFIXES):
        raise SandboxError(f"forbidden in the sandbox: {event}")
    if event == "import":
        name = str(args[0]) if args else ""
        root = name.split(".")[0]
        if root in ALLOWED_IMPORTS or root in {"engine", "numpy"}:
            return
        raise SandboxError(f"import forbidden in the sandbox: {name}")
    if event == "open":
        mode = ""
        if len(args) > 1 and isinstance(args[1], str):
            mode = args[1]
        if any(flag in mode for flag in ("w", "a", "x", "+")):
            raise SandboxError("file writes are forbidden in the sandbox")


sys.addaudithook(_audit)


# ------------------------------------------------------------- импорт в песочнице
def _engine_proxy() -> types.ModuleType:
    from . import LedColor, Module, Waveform, WaveFrame
    from .frame import Frame
    from .mathx import (
        Vec2,
        Vec3,
        clamp,
        inverse_lerp,
        lerp,
        lerp_clamped,
        map_range,
        smoothstep,
    )
    from .waveform import FrameQueue

    proxy = types.ModuleType("engine")
    proxy.Module = Module
    proxy.Frame = Frame
    proxy.Waveform = Waveform
    proxy.WaveFrame = WaveFrame
    proxy.FrameQueue = FrameQueue
    proxy.LedColor = LedColor
    proxy.Vec2 = Vec2
    proxy.Vec3 = Vec3
    proxy.clamp = clamp
    proxy.lerp = lerp
    proxy.lerp_clamped = lerp_clamped
    proxy.inverse_lerp = inverse_lerp
    proxy.map_range = map_range
    proxy.smoothstep = smoothstep
    return proxy


def safe_import(name, globals=None, locals=None, fromlist=(), level=0):  # noqa: A002
    if level:
        raise SandboxError("relative imports are forbidden")
    root = name.split(".")[0]
    if name == "engine" or name.startswith("engine."):
        if name != "engine":
            raise SandboxError("engine submodules are forbidden")
        return _engine_proxy()
    if root == "numpy":
        if name == "numpy":
            return _import(name)
        raise SandboxError(f"numpy submodules are forbidden: {name}")
    if root not in ALLOWED_IMPORTS:
        raise SandboxError(f"import of {name!r} is forbidden in the sandbox")
    return _import(name)


def _import(name: str):
    import importlib

    return importlib.import_module(name)


def _safe_builtins() -> dict:
    base = dict(vars(builtins))
    for name in FORBIDDEN_NAMES:
        base.pop(name, None)
    base["__import__"] = safe_import
    base["print"] = _safe_print
    return base


def _safe_print(*args, **kwargs) -> None:
    try:
        from . import logbus

        kwargs.pop("file", None)
        logbus.push(" ".join(str(item) for item in args) + "\n")
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------- проверка AST
class _Checker(ast.NodeVisitor):
    def __init__(self) -> None:
        self.problems: list[tuple[int, str]] = []

    def _problem(self, node, message: str) -> None:
        self.problems.append((getattr(node, "lineno", 0), message))

    def visit_Import(self, node):
        for alias in node.names:
            if alias.name == "engine" or alias.name.startswith("engine."):
                self._problem(
                    node,
                    "do not import engine: names Module, Frame, LedColor are already available",
                )
            elif alias.name.split(".")[0] not in ALLOWED_IMPORTS:
                self._problem(node, f"import of {alias.name!r} is forbidden")
        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        if node.level:
            self._problem(node, "relative imports are forbidden")
        elif node.module == "engine":
            for alias in node.names:
                if alias.name not in ENGINE_EXPORTS:
                    self._problem(
                        node,
                        f"only {', '.join(ENGINE_EXPORTS)} can be imported from engine",
                    )
        elif (node.module or "").split(".")[0] not in ALLOWED_IMPORTS:
            self._problem(node, f"import from {node.module!r} is forbidden")
        self.generic_visit(node)

    def visit_Attribute(self, node):
        if node.attr in FORBIDDEN_ATTRS:
            self._problem(node, f"attribute {node.attr!r} is forbidden")
        self.generic_visit(node)

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load) and node.id in FORBIDDEN_NAMES:
            self._problem(node, f"name {node.id!r} is forbidden")
        self.generic_visit(node)

    def visit_Call(self, node):
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and func.attr in FORBIDDEN_NUMPY_ATTRS
            and isinstance(func.value, ast.Name)
            and func.value.id in {"np", "numpy"}
        ):
            self._problem(node, f"numpy.{func.attr} is forbidden: it works with files")
        self.generic_visit(node)


def check_source(source: str, filename: str) -> None:
    """Бросает SandboxError, если в исходнике есть запрещённые конструкции."""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as error:
        raise SandboxError(f"{filename}: syntax error: {error}") from error
    checker = _Checker()
    checker.visit(tree)
    if checker.problems:
        line, message = checker.problems[0]
        more = f" (and {len(checker.problems) - 1} more)" if len(checker.problems) > 1 else ""
        raise SandboxError(f"{Path(filename).name}:{line}: {message}{more}")


# ------------------------------------------------------------------- загрузка
def build_namespace(path: Path, source: str) -> dict:
    """Проверяет и выполняет код модуля в песочнице, возвращает его пространство имён."""
    check_source(source, str(path))
    code = compile(source, str(path), "exec")
    namespace: dict = {
        "__name__": "dg_user_module",
        "__file__": str(path),
        "__package__": None,
        "__builtins__": _safe_builtins(),
    }
    with active():
        exec(code, namespace)  # noqa: S102 - код уже проверен
    return namespace


def find_module(namespace: dict, path: Path):
    """Ищет класс-наследник Module или переменную module."""
    from .module import Module

    for value in namespace.values():
        if isinstance(value, type) and issubclass(value, Module) and value is not Module:
            return value()
    instance = namespace.get("module")
    if isinstance(instance, Module):
        return instance
    raise RuntimeError(f"{path.name}: no Module subclass found")
