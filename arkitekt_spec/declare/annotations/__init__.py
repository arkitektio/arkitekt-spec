"""Annotation markers and parsers for Rekuest ports.

User-facing markers placed inside :data:`typing.Annotated` (``Description``,
``Default``, ``Key``, ``Units``, ``Requires``, ``Provides``, ``Tolerance``) live in
:mod:`rekuest.annotations.markers`; the parsers that turn them into
port-building fields live in :mod:`rekuest.annotations.parsers`.
"""

from arkitekt_spec.declare.annotations.markers import (
    Default,
    Description,
    Fits,
    Key,
    Provides,
    Requires,
    Tolerance,
    Units,
)
from arkitekt_spec.declare.annotations.parsers import (
    PortAnnotations,
    extract_annotations,
)

__all__ = [
    "Default",
    "Description",
    "Fits",
    "Key",
    "PortAnnotations",
    "Provides",
    "Requires",
    "Tolerance",
    "Units",
    "extract_annotations",
]
