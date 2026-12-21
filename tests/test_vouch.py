"""The vectors every runtime's implementation must reproduce."""

import json
from pathlib import Path

from arkitekt_spec.vouch import Node, canonical

VECTORS = json.loads(
    (Path(__file__).parent / "fixtures" / "vouch_vectors.json").read_text()
)


def test_canonical_bytes_match_the_vectors() -> None:
    # The first vector is RFC 8785's own example.
    for vector in VECTORS["canonical"]:
        assert canonical(vector["value"]).decode() == vector["canonical"]


def test_node_digests_match_the_vectors() -> None:
    for vector in VECTORS["nodes"]:
        assert Node.model_validate(vector["node"]).digest() == vector["digest"]
