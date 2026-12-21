"""What a service signs when it vouches for a thing: the node statement and its digest.

A node is one thing a service holds (a dataset, an event), named by what it is made of
rather than by an id: its fields, the digests of its bytes, the digests of the nodes it
came from, and the task that made it. Two parties that build the same statement get the
same digest, so a node can be matched across instances and languages.

This module is the format only. Which fields a kind carries is its service's business;
the canonical bytes (RFC 8785, JCS) are what every party must agree on, and
``tests/fixtures/vouch_vectors.json`` pins them for the other runtimes.
"""

import hashlib
import json
import math
from decimal import Decimal
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, Field

#: The digest spelling every party uses: ``sha256:<64 hex>``.
ALGORITHM = "sha256"
#: JCS numbers are IEEE doubles: an integer beyond this cannot be told from its neighbour.
MAX_SAFE_INTEGER = 2**53 - 1


class CanonicalError(ValueError):
    """A value with no canonical form (NaN, an unsafe integer, a non-string key)."""


def _number(value: float) -> str:
    """ECMAScript's Number::toString, which JCS prescribes."""
    if not math.isfinite(value):
        raise CanonicalError(f"{value} has no JSON form")
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    # repr is the shortest round-trip form, as ECMAScript's digits are.
    _, digit_tuple, exponent = Decimal(repr(abs(value))).as_tuple()
    assert isinstance(exponent, int)
    digits = "".join(map(str, digit_tuple)).rstrip("0")
    exponent += len(digit_tuple) - len(digits)
    k, n = len(digits), len(digits) + exponent  # value = 0.<digits> * 10**n
    if k <= n <= 21:
        return sign + digits + "0" * (n - k)
    if 0 < n <= 21:
        return f"{sign}{digits[:n]}.{digits[n:]}"
    if -6 < n <= 0:
        return f"{sign}0.{'0' * -n}{digits}"
    e = n - 1
    mantissa = digits if k == 1 else f"{digits[0]}.{digits[1:]}"
    return f"{sign}{mantissa}e{'+' if e > 0 else '-'}{abs(e)}"


def _utf16(key: str) -> bytes:
    return key.encode("utf-16-be", "surrogatepass")


def _write(value: Any, out: list[str]) -> None:  # noqa: ANN401 -- any JSON value
    if value is None or isinstance(value, bool):
        out.append("null" if value is None else "true" if value else "false")
    elif isinstance(value, int):
        if abs(value) > MAX_SAFE_INTEGER:
            raise CanonicalError(f"{value} is no exact double: send it as a string")
        out.append(str(value))
    elif isinstance(value, float):
        out.append(_number(value))
    elif isinstance(value, str):
        out.append(json.dumps(value, ensure_ascii=False))
    elif isinstance(value, list | tuple):
        out.append("[")
        for index, item in enumerate(cast("list[Any]", value)):
            if index:
                out.append(",")
            _write(item, out)
        out.append("]")
    elif isinstance(value, dict):
        if not all(isinstance(key, str) for key in cast("dict[object, Any]", value)):
            raise CanonicalError("an object's keys are strings")
        items = cast("dict[str, Any]", value)
        out.append("{")
        # JCS sorts keys by UTF-16 code unit, which differs from code points above U+FFFF.
        for index, key in enumerate(sorted(items, key=_utf16)):
            if index:
                out.append(",")
            out.append(json.dumps(key, ensure_ascii=False))
            out.append(":")
            _write(items[key], out)
        out.append("}")
    else:
        raise CanonicalError(f"{type(value).__name__} is no JSON value")


def canonical(value: Any) -> bytes:  # noqa: ANN401 -- any JSON value
    """The RFC 8785 bytes of a JSON value."""
    out: list[str] = []
    _write(value, out)
    return "".join(out).encode("utf-8")


def digest(value: Any) -> str:  # noqa: ANN401 -- any JSON value
    """``sha256:<hex>`` over a JSON value's canonical bytes."""
    return f"{ALGORITHM}:{hashlib.sha256(canonical(value)).hexdigest()}"


class _Statement(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Parent(_Statement):
    """A node this one came from, and what its service says about that step."""

    digest: str
    edge: dict[str, Any] = Field(default_factory=dict)


class Task(_Statement):
    """The run that made a node, as its service recorded it."""

    app: str | None = None
    release: str | None = None
    action_hash: str | None = None
    args_hash: str | None = None


class Node(_Statement):
    """One thing a service vouches for.

    ``kind`` is its structure identifier (``@mikro/arraydataset``). ``payloads`` names the
    byte digests of its stores. Unset and null are the same statement: neither is written.
    """

    kind: str
    version: int = 1
    fields: dict[str, Any] = Field(default_factory=dict)
    payloads: dict[str, str] = Field(default_factory=dict)
    parents: tuple[Parent, ...] = ()
    task: Task | None = None

    def statement(self) -> dict[str, Any]:
        """The JSON that is hashed: parents in digest order, nothing null at the top."""
        data = self.model_dump(mode="json", exclude={"parents", "task"})
        data["parents"] = sorted(
            (parent.model_dump(mode="json") for parent in self.parents),
            key=lambda parent: (parent["digest"], canonical(parent["edge"])),
        )
        if self.task is not None:
            data["task"] = self.task.model_dump(mode="json", exclude_none=True)
        return data

    def digest(self) -> str:
        """This node's digest."""
        return digest(self.statement())
