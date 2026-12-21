"""The vectors every runtime's implementation must reproduce."""

import base64
import json
from pathlib import Path

import pytest

from arkitekt_spec import vouch
from arkitekt_spec.vouch import Node, canonical

VECTORS = json.loads(
    (Path(__file__).parent / "fixtures" / "vouch_vectors.json").read_text(
        encoding="utf-8"
    )
)


def test_canonical_bytes_match_the_vectors() -> None:
    # The first vector is RFC 8785's own example.
    for vector in VECTORS["canonical"]:
        assert canonical(vector["value"]).decode() == vector["canonical"]


def test_node_digests_match_the_vectors() -> None:
    for vector in VECTORS["nodes"]:
        assert Node.model_validate(vector["node"]).digest() == vector["digest"]


def test_a_sealed_manifest_opens_with_its_key_and_no_other() -> None:
    # Ed25519 is deterministic: another runtime sealing the same manifest gets these bytes.
    vector = VECTORS["envelope"]
    envelope = vouch.Envelope.model_validate(vector["envelope"])
    keys = vouch.ed25519_verifiers({"keys": [vector["jwk"]]})
    assert list(keys) == [vector["keyid"]]

    manifest, signer = vouch.unseal(envelope, keys)
    assert signer == vector["keyid"]
    assert manifest.digest() == vector["manifest_digest"]
    assert manifest.entries[0].node is None  # a stub: its parent is named, not shown

    forged = envelope.model_copy(
        update={"payload": base64.b64encode(envelope.body() + b" ").decode()}
    )
    with pytest.raises(vouch.VouchError):
        vouch.unseal(forged, keys)


def test_a_manifest_whose_digest_is_not_its_nodes_is_refused() -> None:
    node = vouch.Node(kind="@example/root")
    manifest = vouch.Manifest(
        issuer=vouch.Issuer(hub="h", service="s"),
        created_at="2026-12-21T12:00:00Z",
        roots=(node.digest(),),
        entries=(
            vouch.Entry(digest=node.digest(), node=vouch.Node(kind="@example/other")),
        ),
    )
    with pytest.raises(vouch.VouchError):
        manifest.check()


def test_a_large_whole_number_is_the_double_it_was_or_refused() -> None:
    assert vouch.canonical(123228000000000000) == vouch.canonical(1.23228e17)
    assert vouch.canonical(10**21) == b"1e+21"
    assert vouch.canonical(128176000000000004194304) == vouch.canonical(1.28176e23)
    with pytest.raises(vouch.CanonicalError):
        vouch.canonical(2**53 + 1)
