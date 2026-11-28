"""Small dependency-free math helpers for session modules.

The module is plain Python: only ``math`` is imported, no numpy, no global
state. Every function is pure and every vector operation returns a new vector
instead of mutating an operand, so a module may use these helpers freely from
inside the sandbox.
"""

from __future__ import annotations

import math

__all__ = [
    "Vec2",
    "Vec3",
    "clamp",
    "inverse_lerp",
    "lerp",
    "lerp_clamped",
    "map_range",
    "smoothstep",
]


# --------------------------------------------------------------------- scalars
def clamp(value: float, low: float, high: float) -> float:
    """Return ``value`` limited to the inclusive range ``low..high``."""
    return max(low, min(high, value))


def lerp(a: float, b: float, t: float) -> float:
    """Interpolate from ``a`` to ``b``; ``t`` outside 0..1 extrapolates."""
    return a + (b - a) * t


def lerp_clamped(a: float, b: float, t: float) -> float:
    """Interpolate from ``a`` to ``b`` with ``t`` clamped to 0..1."""
    return lerp(a, b, clamp(t, 0.0, 1.0))


def inverse_lerp(a: float, b: float, value: float) -> float:
    """Return where ``value`` lies between ``a`` and ``b``; 0.0 when ``a == b``."""
    if a == b:
        return 0.0
    return (value - a) / (b - a)


def map_range(
    value: float,
    in_low: float,
    in_high: float,
    out_low: float,
    out_high: float,
    clamped: bool = True,
) -> float:
    """Map ``value`` from ``in_low..in_high`` onto ``out_low..out_high``.

    ``clamped=True`` (the default) keeps the result inside the output range;
    ``clamped=False`` extrapolates linearly past either end.
    """
    position = inverse_lerp(in_low, in_high, value)
    if clamped:
        position = clamp(position, 0.0, 1.0)
    return lerp(out_low, out_high, position)


def smoothstep(t: float) -> float:
    """Smooth 0..1 ramp: clamped ``t*t*(3 - 2t)`` with zero end slopes."""
    t = clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# ------------------------------------------------------------------------ 2D
class Vec2:
    """2D vector with the usual arithmetic; operations return new vectors."""

    __slots__ = ("x", "y")

    def __init__(self, x: float = 0.0, y: float = 0.0) -> None:
        self.x = float(x)
        self.y = float(y)

    # ---------------------------------------------------------- арифметика
    def __add__(self, other):
        if isinstance(other, Vec2):
            return Vec2(self.x + other.x, self.y + other.y)
        return NotImplemented

    def __sub__(self, other):
        if isinstance(other, Vec2):
            return Vec2(self.x - other.x, self.y - other.y)
        return NotImplemented

    def __neg__(self):
        return Vec2(-self.x, -self.y)

    def __mul__(self, other):
        # A number scales both components; another vector multiplies them
        # component by component (useful in drawing code).
        if isinstance(other, Vec2):
            return Vec2(self.x * other.x, self.y * other.y)
        if isinstance(other, (int, float)):
            return Vec2(self.x * other, self.y * other)
        return NotImplemented

    __rmul__ = __mul__

    def __truediv__(self, other):
        if isinstance(other, Vec2):
            return Vec2(self.x / other.x, self.y / other.y)
        if isinstance(other, (int, float)):
            return Vec2(self.x / other, self.y / other)
        return NotImplemented

    def __eq__(self, other):
        if isinstance(other, Vec2):
            return self.x == other.x and self.y == other.y
        return NotImplemented

    def __iter__(self):
        return iter((self.x, self.y))

    def __repr__(self) -> str:
        return f"Vec2({self.x:g}, {self.y:g})"

    # ------------------------------------------------------------ свойства
    @property
    def length(self) -> float:
        """Euclidean length of the vector."""
        return math.hypot(self.x, self.y)

    @property
    def length_squared(self) -> float:
        """Squared length; cheaper than ``length`` when comparing distances."""
        return self.x * self.x + self.y * self.y

    @property
    def angle(self) -> float:
        """Direction in degrees from the +X axis, in ``-180..180``."""
        return math.degrees(math.atan2(self.y, self.x))

    # ------------------------------------------------------------- методы
    def normalized(self) -> "Vec2":
        """Return a unit vector in the same direction; zero stays zero."""
        length = self.length
        if length == 0.0:
            return Vec2(0.0, 0.0)
        return Vec2(self.x / length, self.y / length)

    def dot(self, other: "Vec2") -> float:
        """Scalar dot product with ``other``."""
        return self.x * other.x + self.y * other.y

    def distance_to(self, other: "Vec2") -> float:
        """Distance between the tips of this vector and ``other``."""
        return math.hypot(self.x - other.x, self.y - other.y)

    def lerp(self, other: "Vec2", t: float) -> "Vec2":
        """Interpolate from this vector to ``other``; ``t`` is not clamped."""
        return Vec2(lerp(self.x, other.x, t), lerp(self.y, other.y, t))

    def rotated(self, degrees: float) -> "Vec2":
        """Return this vector rotated counter-clockwise by ``degrees``."""
        angle = math.radians(degrees)
        cos, sin = math.cos(angle), math.sin(angle)
        return Vec2(self.x * cos - self.y * sin, self.x * sin + self.y * cos)

    def as_tuple(self) -> tuple[float, float]:
        """Return the components as a plain ``(x, y)`` tuple."""
        return (self.x, self.y)


# ------------------------------------------------------------------------ 3D
class Vec3:
    """3D vector with the usual arithmetic; operations return new vectors."""

    __slots__ = ("x", "y", "z")

    def __init__(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> None:
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)

    # ---------------------------------------------------------- арифметика
    def __add__(self, other):
        if isinstance(other, Vec3):
            return Vec3(self.x + other.x, self.y + other.y, self.z + other.z)
        return NotImplemented

    def __sub__(self, other):
        if isinstance(other, Vec3):
            return Vec3(self.x - other.x, self.y - other.y, self.z - other.z)
        return NotImplemented

    def __neg__(self):
        return Vec3(-self.x, -self.y, -self.z)

    def __mul__(self, other):
        # A number scales every component; another vector multiplies them
        # component by component.
        if isinstance(other, Vec3):
            return Vec3(self.x * other.x, self.y * other.y, self.z * other.z)
        if isinstance(other, (int, float)):
            return Vec3(self.x * other, self.y * other, self.z * other)
        return NotImplemented

    __rmul__ = __mul__

    def __truediv__(self, other):
        if isinstance(other, Vec3):
            return Vec3(self.x / other.x, self.y / other.y, self.z / other.z)
        if isinstance(other, (int, float)):
            return Vec3(self.x / other, self.y / other, self.z / other)
        return NotImplemented

    def __eq__(self, other):
        if isinstance(other, Vec3):
            return self.x == other.x and self.y == other.y and self.z == other.z
        return NotImplemented

    def __iter__(self):
        return iter((self.x, self.y, self.z))

    def __repr__(self) -> str:
        return f"Vec3({self.x:g}, {self.y:g}, {self.z:g})"

    # ------------------------------------------------------------ свойства
    @property
    def length(self) -> float:
        """Euclidean length of the vector."""
        return math.sqrt(self.x * self.x + self.y * self.y + self.z * self.z)

    @property
    def length_squared(self) -> float:
        """Squared length; cheaper than ``length`` when comparing distances."""
        return self.x * self.x + self.y * self.y + self.z * self.z

    # ------------------------------------------------------------- методы
    def normalized(self) -> "Vec3":
        """Return a unit vector in the same direction; zero stays zero."""
        length = self.length
        if length == 0.0:
            return Vec3(0.0, 0.0, 0.0)
        return Vec3(self.x / length, self.y / length, self.z / length)

    def dot(self, other: "Vec3") -> float:
        """Scalar dot product with ``other``."""
        return self.x * other.x + self.y * other.y + self.z * other.z

    def cross(self, other: "Vec3") -> "Vec3":
        """Cross product ``self x other``, perpendicular to both vectors."""
        return Vec3(
            self.y * other.z - self.z * other.y,
            self.z * other.x - self.x * other.z,
            self.x * other.y - self.y * other.x,
        )

    def distance_to(self, other: "Vec3") -> float:
        """Distance between the tips of this vector and ``other``."""
        return math.sqrt(
            (self.x - other.x) ** 2
            + (self.y - other.y) ** 2
            + (self.z - other.z) ** 2
        )

    def lerp(self, other: "Vec3", t: float) -> "Vec3":
        """Interpolate from this vector to ``other``; ``t`` is not clamped."""
        return Vec3(
            lerp(self.x, other.x, t),
            lerp(self.y, other.y, t),
            lerp(self.z, other.z, t),
        )

    def as_tuple(self) -> tuple[float, float, float]:
        """Return the components as a plain ``(x, y, z)`` tuple."""
        return (self.x, self.y, self.z)
