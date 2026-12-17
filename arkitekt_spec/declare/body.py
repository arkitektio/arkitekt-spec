"""A movable agent's body (RFC-2): where it is within its frame, as only the agent itself says.

A person places the frame in a room; the agent moves its body within it. An action of an app made
with ``App(..., movable=True)`` takes it as a parameter, never as an argument::

    @app.action
    def drive_to_bench(body: Body) -> None:
        with body.moving(to=Pose(x="2.4 m", turn=90)):
            base.drive(2.4, 90)

A background task takes one too, to report as it drives. Report as often as is useful.
"""

from contextlib import AbstractAsyncContextManager, AbstractContextManager

from arkitekt_spec.declare.geometry import Pose


class Body:
    """Where a movable agent is within its frame, to report. The runtime hands in its own."""

    def update_pose(self, pose: Pose) -> None:
        """Say where it is now; within :meth:`moving`, still on its way."""
        raise NotImplementedError

    async def aupdate_pose(self, pose: Pose) -> None:
        """:meth:`update_pose`, in async code."""
        raise NotImplementedError

    def moving(self, to: Pose | None = None) -> AbstractContextManager[None]:
        """On its way while the block runs: placed at ``to`` when it ends (without one, where it
        last said it was), unsure if it raises or is stopped."""
        raise NotImplementedError

    def amoving(self, to: Pose | None = None) -> AbstractAsyncContextManager[None]:
        """:meth:`moving`, in async code."""
        raise NotImplementedError


def is_body(annotation: object) -> bool:
    """Whether a parameter annotated so receives the agent's body."""
    from arkitekt_spec.declare.agents.types import unwrap_injectable

    cls = unwrap_injectable(annotation)
    return isinstance(cls, type) and issubclass(cls, Body)


__all__ = ["Body", "is_body"]
