"""Locks of other agents (RFC-2, Part 6c).

A protocol demands a lock of the agent bound to it (``motion: Lock``); a run has it for a block,
during which that agent does nothing else that needs it. What the run calls inside runs under it::

    with microscope.motion:
        microscope.to_load_position()
        arm.carry(holder, to_stage)

Several at once: ``with locked(microscope.motion, stainer.door):``. A thing's is
``holder.moving``, which every thing has.
"""

from types import TracebackType

from arkitekt_spec.declare.routes import unwrap


class Lock:
    """A protocol attribute: the bound agent has a lock of that name, and lends it. Entered
    (``with`` or ``async with``), it waits until the run has it. One made in a test locks
    nothing."""

    def together(self, others: "tuple[Lock, ...]") -> "Lock":
        """This lock and ``others`` as one (:func:`locked`)."""
        return self

    def __enter__(self) -> None:
        return None

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        return None

    async def __aenter__(self) -> None:
        return None

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        return None


def locked(lock: Lock, *others: Lock) -> Lock:
    """Have all of these locks for a block, asked for together."""
    return lock.together(others) if others else lock


def is_lock(annotation: object) -> bool:
    """Whether a protocol attribute demands a lock."""
    return unwrap(annotation) is Lock


__all__ = ["Lock", "is_lock", "locked"]
