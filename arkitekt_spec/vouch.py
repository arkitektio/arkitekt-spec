"""What a service signs when it vouches for a thing: the node statement and its digest.

A node is one thing a service holds (a dataset, an event), named by what it is made of
rather than by an id: its fields, the digests of its bytes, the digests of the nodes it
came from, and the task that made it. Two parties that build the same statement get the
same digest, so a node can be matched across instances and languages.

This module is the format only. Which fields a kind carries is its service's business;
the canonical bytes (RFC 8785, JCS) are what every party must agree on, and
``tests/fixtures/vouch_vectors.json`` pins them for the other runtimes.
"""

import base64
import hashlib
import json
import math
from collections.abc import Callable, Mapping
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
        if abs(value) <= MAX_SAFE_INTEGER:
            out.append(str(value))
        elif abs(value) < 10**300 and value in (
            int(float(value)),
            int(Decimal(repr(float(value)))),
        ):
            # A double written out in full: exactly (a kanne quantity in nano units), or by
            # its shortest digits (a float Postgres stored as a number).
            out.append(_number(float(value)))
        else:
            raise CanonicalError(f"{value} is no exact double: send it as a string")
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


# --- the signed manifest ------------------------------------------------------------------

#: The DSSE payload type of a lineage manifest.
PAYLOAD_TYPE = "application/vnd.arkitekt.lineage+json"

Sign = Callable[[bytes], bytes]
#: ``(message, signature)``: whether the signature is this key's.
Verify = Callable[[bytes, bytes], bool]


class VouchError(ValueError):
    """A manifest or envelope that does not hold: the message says what is wrong."""


class Issuer(_Statement):
    """Who signs: a service instance of a hub, for one organization."""

    hub: str
    service: str
    organization: str | None = None


class Entry(_Statement):
    """One node of a manifest. Without ``node`` it is a stub: named by digest, not disclosed.

    ``labels`` are what may change without changing the node (its name): signed with the
    manifest, never part of the digest.
    """

    digest: str
    node: Node | None = None
    labels: dict[str, Any] = Field(default_factory=dict)


class Manifest(_Statement):
    """What an instance vouches for in one export.

    ``previous`` is the digest of the issuer's export before this one, so its exports
    form a chain.
    """

    version: int = 1
    issuer: Issuer
    created_at: str
    roots: tuple[str, ...]
    entries: tuple[Entry, ...]
    previous: str | None = None

    def check(self) -> None:
        """Every digest is its node's, and every root and parent is an entry."""
        held: set[str] = set()
        for entry in self.entries:
            if entry.digest in held:
                raise VouchError(f"{entry.digest} is listed twice")
            held.add(entry.digest)
            if entry.node is not None and entry.node.digest() != entry.digest:
                raise VouchError(f"{entry.digest} is not the digest of its node")
        for entry in self.entries:
            for parent in entry.node.parents if entry.node else ():
                if parent.digest not in held:
                    raise VouchError(
                        f"{entry.digest} names a parent the manifest lacks"
                    )
        for root in self.roots:
            if root not in held:
                raise VouchError(f"The root {root} is not in the manifest")

    def digest(self) -> str:
        """This manifest's digest: what the next export names as ``previous``."""
        return digest(self.model_dump(mode="json", exclude_none=True))


class Signature(_Statement):
    keyid: str
    sig: str


class Envelope(_Statement):
    """A DSSE envelope: the payload as it was signed, and who signed it."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    payload: str
    payload_type: str = Field(default=PAYLOAD_TYPE, alias="payloadType")
    signatures: tuple[Signature, ...]

    def body(self) -> bytes:
        return base64.b64decode(self.payload)


def pae(payload_type: str, payload: bytes) -> bytes:
    """DSSE's pre-authentication encoding: the bytes a signature is over."""
    kind = payload_type.encode("utf-8")
    return b"DSSEv1 %d %b %d %b" % (len(kind), kind, len(payload), payload)


def seal(manifest: Manifest, *, keyid: str, sign: Sign) -> Envelope:
    """``manifest`` signed once, over its canonical bytes."""
    manifest.check()
    payload = canonical(manifest.model_dump(mode="json", exclude_none=True))
    signature = sign(pae(PAYLOAD_TYPE, payload))
    return Envelope(
        payload=base64.b64encode(payload).decode("ascii"),
        signatures=(
            Signature(keyid=keyid, sig=base64.b64encode(signature).decode("ascii")),
        ),
    )


def unseal(envelope: Envelope, keys: Mapping[str, Verify]) -> tuple[Manifest, str]:
    """The manifest of ``envelope`` and the key that signed it, or a :class:`VouchError`.

    ``keys`` are the keys the caller trusts, by key id. Whether the key may speak for the
    manifest's issuer is the caller's to decide.
    """
    if envelope.payload_type != PAYLOAD_TYPE:
        raise VouchError(f"{envelope.payload_type} is no lineage manifest")
    payload = envelope.body()
    message = pae(envelope.payload_type, payload)
    signer = next(
        (
            signature.keyid
            for signature in envelope.signatures
            if signature.keyid in keys
            and keys[signature.keyid](message, base64.b64decode(signature.sig))
        ),
        None,
    )
    if signer is None:
        raise VouchError("No trusted key signed this")
    manifest = Manifest.model_validate_json(payload)
    if canonical(manifest.model_dump(mode="json", exclude_none=True)) != payload:
        raise VouchError("The payload is not in canonical form")
    manifest.check()
    return manifest, signer


def _unpadded(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def thumbprint(jwk: Mapping[str, Any]) -> str:
    """An Ed25519 JWK's RFC 7638 thumbprint: the key id a trust bundle lists it under."""
    members = {"crv": jwk["crv"], "kty": jwk["kty"], "x": jwk["x"]}
    hashed = hashlib.sha256(canonical(members)).digest()
    return base64.urlsafe_b64encode(hashed).rstrip(b"=").decode("ascii")


def ed25519_verifiers(jwks: Mapping[str, Any]) -> dict[str, Verify]:
    """A verifier per Ed25519 key of a JWKS, by thumbprint. Needs ``cryptography``."""
    from cryptography.exceptions import InvalidSignature  # noqa: PLC0415 -- optional
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (  # noqa: PLC0415
        Ed25519PublicKey,
    )

    def verifier(key: Ed25519PublicKey) -> Verify:
        def verify(message: bytes, signature: bytes) -> bool:
            try:
                key.verify(signature, message)
            except InvalidSignature:
                return False
            return True

        return verify

    return {
        thumbprint(jwk): verifier(
            Ed25519PublicKey.from_public_bytes(_unpadded(jwk["x"]))
        )
        for jwk in jwks.get("keys", [])
        if jwk.get("kty") == "OKP" and jwk.get("crv") == "Ed25519"
    }
