"""Lengths, boxes, poses and how things fit in slots (RFC-2).

Y is up, as in glTF and three.js; the wire carries meters. A placed thing's origin is its base
centre: the middle of its bottom face. Lengths are written with their unit (``"127.76 mm"``, a
pint or kanne quantity): a bare number is refused.
"""

import json
import math
import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

_UNITS = {
    "nm": 1e-9,
    "um": 1e-6,
    "µm": 1e-6,
    "μm": 1e-6,
    "mm": 1e-3,
    "cm": 1e-2,
    "m": 1.0,
}
_LENGTH = re.compile(r"\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*(\S+)\s*")


class _Magnitude(Protocol):
    @property
    def magnitude(self) -> float: ...


class _Quantity(Protocol):
    def to(self, unit: str, /) -> _Magnitude: ...


def meters(value: object) -> float:
    """``value``, a length with its unit (``"2.5 cm"``, a pint or kanne quantity), in meters."""
    if isinstance(value, (int, float)):
        raise TypeError(
            f"A length needs its unit: {value!r} is a bare number ('{value} mm', or a pint quantity)"
        )
    if isinstance(value, str):
        found = _LENGTH.fullmatch(value)
        if found is None or found[2] not in _UNITS:
            raise ValueError(
                f"{value!r} is no length: a number and one of {', '.join(_UNITS)}"
            )
        return float(found[1]) * _UNITS[found[2]]
    quantity = getattr(value, "quantity", value)  # a kanne quantity wraps a pint one
    if not callable(getattr(quantity, "to", None)):
        raise TypeError(f"{value!r} is no length: give a unit ('127.76 mm')")
    try:
        return float(cast(_Quantity, quantity).to("meter").magnitude)
    except Exception as error:  # pint's DimensionalityError
        raise TypeError(f"{value!r} is no length") from error


@dataclass(frozen=True, init=False)
class Extent:
    """A box: wide (x), tall (y, up), deep (z), each a length. Kept in meters."""

    x: float
    y: float
    z: float

    def __init__(self, x: object, y: object, z: object) -> None:
        object.__setattr__(self, "x", meters(x))
        object.__setattr__(self, "y", meters(y))
        object.__setattr__(self, "z", meters(z))

    def as_list(self) -> list[float]:
        return [self.x, self.y, self.z]


@dataclass(frozen=True)
class Within:
    """A slot that takes whatever fits inside its box (a bench area, a shelf). The box is
    centred on the slot's origin and rises from it."""

    extent: Extent


@dataclass(frozen=True, init=False)
class Seat:
    """A slot a thing seats in (a deck position, a stage insert): its base matches the box's
    width and depth within ``tolerance``, and it is no taller than the box."""

    extent: Extent
    tolerance: float

    def __init__(self, extent: Extent, tolerance: object) -> None:
        object.__setattr__(self, "extent", extent)
        object.__setattr__(self, "tolerance", meters(tolerance))


@dataclass(frozen=True, init=False)
class Shell:
    """What an arm could reach: everything within ``outer`` of its shoulder, but not closer than
    ``inner``, measured at its grip point."""

    outer: float
    inner: float | None

    def __init__(self, outer: object, *, inner: object = None) -> None:
        object.__setattr__(self, "outer", meters(outer))
        object.__setattr__(self, "inner", None if inner is None else meters(inner))
        if self.outer <= 0 or not 0 <= (self.inner or 0.0) < self.outer:
            raise ValueError("A shell's outer radius is above its inner one, and zero")


@dataclass(frozen=True, init=False)
class Pose:
    """Where an origin sits on its owner: moved by lengths, turned ``turn`` degrees about the
    up axis (y)."""

    x: float
    y: float
    z: float
    turn: float

    def __init__(
        self,
        x: object = "0 m",
        y: object = "0 m",
        z: object = "0 m",
        *,
        turn: float = 0.0,
    ) -> None:
        object.__setattr__(self, "x", meters(x))
        object.__setattr__(self, "y", meters(y))
        object.__setattr__(self, "z", meters(z))
        object.__setattr__(self, "turn", float(turn))

    def matrix(self) -> tuple[tuple[float, ...], ...]:
        """A 4x4 affine, row-major, in meters."""
        c, s = math.cos(math.radians(self.turn)), math.sin(math.radians(self.turn))
        return (
            (c, 0.0, s, self.x),
            (0.0, 1.0, 0.0, self.y),
            (-s, 0.0, c, self.z),
            (0.0, 0.0, 0.0, 1.0),
        )


# --------------------------------------------------------------------------- #
# A GLB's bounds                                                               #
# --------------------------------------------------------------------------- #

_Matrix = list[list[float]]
_NORMALIZED = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0}


def _multiply(a: _Matrix, b: _Matrix) -> _Matrix:
    return [
        [sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)
    ]


def _local(node: dict[str, object]) -> _Matrix:
    if "matrix" in node:  # glTF keeps it column-major
        m = cast(list[float], node["matrix"])
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    tx, ty, tz = cast(list[float], node.get("translation", [0.0, 0.0, 0.0]))
    qx, qy, qz, qw = cast(list[float], node.get("rotation", [0.0, 0.0, 0.0, 1.0]))
    sx, sy, sz = cast(list[float], node.get("scale", [1.0, 1.0, 1.0]))
    r = [
        [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
        [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
        [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
    ]
    t = (tx, ty, tz)
    return [[r[i][0] * sx, r[i][1] * sy, r[i][2] * sz, t[i]] for i in range(3)] + [
        [0.0, 0.0, 0.0, 1.0]
    ]


def glb_bounds(path: Path) -> tuple[list[float], list[float]]:
    """The min and max corner, in meters, of what the GLB at ``path`` shows: every mesh of its
    scene, through its nodes' transforms."""
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise ValueError(f"{path.name} is no GLB")
    length, kind = struct.unpack_from("<I4s", data, 12)
    if kind != b"JSON":
        raise ValueError(f"{path.name} has no JSON chunk")
    gltf = cast(dict[str, list[dict[str, object]]], json.loads(data[20 : 20 + length]))
    scenes, nodes = gltf.get("scenes", []), gltf.get("nodes", [])
    meshes, accessors = gltf.get("meshes", []), gltf.get("accessors", [])
    scene = cast(int, cast(dict[str, object], gltf).get("scene", 0))
    low, high = [math.inf] * 3, [-math.inf] * 3

    def box(accessor: dict[str, object]) -> tuple[list[float], list[float]]:
        lo, hi = cast(list[float], accessor["min"]), cast(list[float], accessor["max"])
        if accessor.get("normalized"):
            scale = _NORMALIZED[cast(int, accessor["componentType"])]
            lo, hi = (
                [max(v / scale, -1.0) for v in lo],
                [max(v / scale, -1.0) for v in hi],
            )
        return lo, hi

    def visit(index: int, parent: _Matrix) -> None:
        node = nodes[index]
        world = _multiply(parent, _local(node))
        if "mesh" in node:
            for primitive in cast(
                list[dict[str, dict[str, int]]],
                meshes[cast(int, node["mesh"])]["primitives"],
            ):
                lo, hi = box(accessors[primitive["attributes"]["POSITION"]])
                for corner in (
                    (x, y, z)
                    for x in (lo[0], hi[0])
                    for y in (lo[1], hi[1])
                    for z in (lo[2], hi[2])
                ):
                    for i in range(3):
                        v = sum(world[i][k] * corner[k] for k in range(3)) + world[i][3]
                        low[i], high[i] = min(low[i], v), max(high[i], v)
        for child in cast(list[int], node.get("children", [])):
            visit(child, world)

    identity = [[float(i == j) for j in range(4)] for i in range(4)]
    roots = (
        cast(list[int], scenes[scene]["nodes"]) if scenes else list(range(len(nodes)))
    )
    for root in roots:
        visit(root, identity)
    if math.isinf(low[0]):
        raise ValueError(f"{path.name} shows no mesh")
    return low, high


def footprint_of(path: Path) -> tuple[float, float, float]:
    """The box a model takes, in meters. The room view puts its base centre on the origin."""
    low, high = glb_bounds(path)
    return (high[0] - low[0], high[1] - low[1], high[2] - low[2])


__all__ = [
    "Extent",
    "Pose",
    "Seat",
    "Shell",
    "Within",
    "footprint_of",
    "glb_bounds",
    "meters",
]
