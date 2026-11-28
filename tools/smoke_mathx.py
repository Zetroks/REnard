"""Math helpers: scalars, Vec2, Vec3 and their sandbox exports.

Run:  python tools/smoke_mathx.py
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "_vendor"
if VENDOR.is_dir():
    sys.path.append(str(VENDOR))

from engine import Vec2, Vec3, clamp, inverse_lerp, lerp, lerp_clamped, map_range, smoothstep  # noqa: E402
from engine import sandbox  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


def close(a: float, b: float, eps: float = 1e-9) -> bool:
    return abs(a - b) <= eps


def main() -> int:
    print("1) clamp")
    check("inside", clamp(5, 0, 10) == 5)
    check("below", clamp(-3, 0, 10) == 0)
    check("above", clamp(42, 0, 10) == 10)
    check("edge low", clamp(0, 0, 10) == 0)
    check("edge high", clamp(10, 0, 10) == 10)
    check("int stays int", isinstance(clamp(5, 0, 10), int))

    print("2) lerp / lerp_clamped")
    check("t=0", lerp(10, 20, 0.0) == 10)
    check("t=1", lerp(10, 20, 1.0) == 20)
    check("t=0.25", lerp(10, 20, 0.25) == 12.5)
    check("extrapolates", lerp(10, 20, 2.0) == 30)
    check("clamped above", lerp_clamped(10, 20, 2.0) == 20)
    check("clamped below", lerp_clamped(10, 20, -1.0) == 10)
    check("reversed range", lerp(10, 0, 0.5) == 5)
    check("lerp does not mutate", lerp(1, 2, 0.5) == 1.5)

    print("3) inverse_lerp")
    check("midpoint", inverse_lerp(0, 100, 50) == 0.5)
    check("start", inverse_lerp(0, 100, 0) == 0.0)
    check("end", inverse_lerp(0, 100, 100) == 1.0)
    check("outside", inverse_lerp(0, 100, 150) == 1.5)
    check("degenerate a == b", inverse_lerp(7, 7, 123) == 0.0)

    print("4) map_range")
    check("middle", close(map_range(50, 0, 100, 0, 1), 0.5))
    check("below clamped", map_range(-50, 0, 100, 0, 1) == 0.0)
    check("above clamped", map_range(150, 0, 100, 0, 1) == 1.0)
    check("below unclamped", map_range(-50, 0, 100, 0, 1, clamped=False) == -0.5)
    check("above unclamped", map_range(150, 0, 100, 0, 1, clamped=False) == 1.5)
    check("output range", map_range(25, 0, 100, 10, 20) == 12.5)
    check("inverted input", map_range(25, 100, 0, 0, 1) == 0.75)
    check("inverted output", map_range(25, 0, 100, 100, 0) == 75.0)
    check("degenerate input", map_range(5, 3, 3, 100, 200) == 100.0)

    print("5) smoothstep")
    check("t=0", smoothstep(0.0) == 0.0)
    check("t=1", smoothstep(1.0) == 1.0)
    check("t=0.5", smoothstep(0.5) == 0.5)
    check("t=0.25", smoothstep(0.25) == 0.15625)
    check("clamped low", smoothstep(-2.0) == 0.0)
    check("clamped high", smoothstep(3.0) == 1.0)

    print("6) Vec2 arithmetic")
    a, b = Vec2(3, 4), Vec2(1, 2)
    check("add", (a + b).as_tuple() == (4.0, 6.0))
    check("sub", (a - b).as_tuple() == (2.0, 2.0))
    check("neg", (-a).as_tuple() == (-3.0, -4.0))
    check("mul scalar", (a * 2).as_tuple() == (6.0, 8.0))
    check("rmul scalar", (2 * a).as_tuple() == (6.0, 8.0))
    check("div scalar", (a / 2).as_tuple() == (1.5, 2.0))
    check("mul vector", (a * b).as_tuple() == (3.0, 8.0))
    check("div vector", (b / Vec2(2, 4)).as_tuple() == (0.5, 0.5))
    check("add unsupported type", isinstance(_raises(lambda: a + (1, 2)), TypeError))
    check("equality", Vec2(3, 4) == a)
    check("inequality", Vec2(3, 5) != a)
    check("iteration", tuple(a) == (3.0, 4.0))
    check("repr", repr(Vec2(1, 2)) == "Vec2(1, 2)", repr(Vec2(1, 2)))

    print("7) Vec2 length, normalize, dot, distance, lerp, rotate, angle")
    check("length", a.length == 5.0)
    check("length_squared", a.length_squared == 25.0)
    check("normalized", close(a.normalized().x, 0.6) and close(a.normalized().y, 0.8))
    check("normalized length 1", close(a.normalized().length, 1.0))
    check("zero normalized", Vec2(0, 0).normalized().as_tuple() == (0.0, 0.0))
    check("dot", a.dot(b) == 11.0)
    check("distance", a.distance_to(b) == math.hypot(2, 2))
    check("vector lerp", Vec2(0, 0).lerp(Vec2(10, 20), 0.25).as_tuple() == (2.5, 5.0))
    check("rotate 90", close(Vec2(1, 0).rotated(90).x, 0.0) and close(Vec2(1, 0).rotated(90).y, 1.0))
    rotated_180 = Vec2(2, 0).rotated(180)
    check("rotate 180", close(rotated_180.x, -2.0) and close(rotated_180.y, 0.0), str(rotated_180))
    check("rotate 360", Vec2(1, 0).rotated(360) == Vec2(1, 0) or close(Vec2(1, 0).rotated(360).x, 1.0))
    check("angle +x", Vec2(1, 0).angle == 0.0)
    check("angle +y", Vec2(0, 1).angle == 90.0)
    check("angle -y", Vec2(0, -1).angle == -90.0)
    check("angle zero", Vec2(0, 0).angle == 0.0)
    check("as_tuple", a.as_tuple() == (3.0, 4.0))
    check("input not mutated", a.as_tuple() == (3.0, 4.0) and b.as_tuple() == (1.0, 2.0))

    print("8) Vec3 arithmetic and products")
    p, q = Vec3(3, 4, 0), Vec3(0, 0, 2)
    check("add", (p + q).as_tuple() == (3.0, 4.0, 2.0))
    check("sub", (p - q).as_tuple() == (3.0, 4.0, -2.0))
    check("mul scalar", (p * 2).as_tuple() == (6.0, 8.0, 0.0))
    check("div scalar", (p / 2).as_tuple() == (1.5, 2.0, 0.0))
    check("length", p.length == 5.0)
    check("length_squared", p.length_squared == 25.0)
    check("normalized", close(p.normalized().x, 0.6) and close(p.normalized().y, 0.8))
    check("zero normalized", Vec3(0, 0, 0).normalized().as_tuple() == (0.0, 0.0, 0.0))
    check("dot", p.dot(q) == 0.0)
    check("cross x*y=z", Vec3(1, 0, 0).cross(Vec3(0, 1, 0)) == Vec3(0, 0, 1))
    check("cross anti-commutes", Vec3(0, 1, 0).cross(Vec3(1, 0, 0)) == Vec3(0, 0, -1))
    check("cross perpendicular", close(p.cross(q).dot(p), 0.0) and close(p.cross(q).dot(q), 0.0))
    check("distance", Vec3(0, 0, 0).distance_to(Vec3(3, 4, 0)) == 5.0)
    check("lerp", Vec3(0, 0, 0).lerp(Vec3(10, 20, 30), 0.5).as_tuple() == (5.0, 10.0, 15.0))
    check("equality", Vec3(1, 2, 3) == Vec3(1, 2, 3))
    check("as_tuple", p.as_tuple() == (3.0, 4.0, 0.0))
    check("input not mutated", p.as_tuple() == (3.0, 4.0, 0.0) and q.as_tuple() == (0.0, 0.0, 2.0))

    print("9) Sandbox exports: from engine import Vec2, map_range, ...")
    source = (
        "from engine import (\n"
        "    Vec2, Vec3, clamp, inverse_lerp, lerp, lerp_clamped, map_range, smoothstep,\n"
        ")\n"
        "v = Vec2(3, 4)\n"
        "unit = v.normalized()\n"
        "mapped = map_range(150, 0, 100, 0, 1, clamped=False)\n"
        "step = smoothstep(0.5)\n"
        "crossed = Vec3(1, 0, 0).cross(Vec3(0, 1, 0))\n"
    )
    try:
        namespace = sandbox.build_namespace(Path("mathx_probe.py"), source)
        sandbox_ok = True
        sandbox_error = ""
    except Exception as error:  # noqa: BLE001
        namespace = {}
        sandbox_ok = False
        sandbox_error = repr(error)
    check("sandbox loads math helpers", sandbox_ok, sandbox_error)
    check("Vec2 works inside", namespace.get("v", Vec2()).length == 5.0)
    check("map_range works inside", namespace.get("mapped") == 1.5)
    check("smoothstep works inside", namespace.get("step") == 0.5)
    check("cross works inside", namespace.get("crossed") == Vec3(0, 0, 1))

    denied = False
    try:
        sandbox.build_namespace(Path("bad_engine_import.py"), "from engine import Engine\n")
    except sandbox.SandboxError:
        denied = True
    check("from engine import Engine still denied", denied)
    denied = False
    try:
        sandbox.build_namespace(Path("bad_import.py"), "import engine\n")
    except sandbox.SandboxError:
        denied = True
    check("import engine still denied", denied)

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("OK: all checks passed")
    return 0


def _raises(callback):
    try:
        callback()
    except Exception as error:  # noqa: BLE001
        return error
    return None


if __name__ == "__main__":
    raise SystemExit(main())
