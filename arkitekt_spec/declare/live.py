"""A blok shown live: an inform the task changes while it is open.

An inform of an interactions protocol returning :class:`Live` is one::

    @app.interactions
    class ScanUI(Protocol):
        @inform(SCAN_BSX)
        def scan(self, done: int, total: int, last: Image | None = None) -> Live:
            \"\"\"Scanning.\"\"\"

    async with ui.scan(done=0, total=9) as live:
        await live.aupdate(done=1, last=image)

Entering shows the blok. Leaving ends it where it stands: done, or failed or stopped with what
the block raised. A sync action enters it with ``with`` and calls ``live.update(...)``.
"""

import logging
from abc import ABC, abstractmethod
from types import TracebackType
from typing import Any

logger = logging.getLogger("arkitekt.task")


class Live(ABC):
    """A blok shown while the block runs, changed in place.

    Changes never wait for whoever sees them: the newest state is what is shown, at most a few
    times a second, and the last one always. One the server cannot make is logged, never raised.
    """

    @abstractmethod
    async def aupdate(self, **args: Any) -> None:
        """Change the args named; the others stay as they are.

        Raises:
            TypeError: On an arg the inform does not have.
            RuntimeError: Outside of the ``with`` block.
        """
        ...

    @abstractmethod
    def update(self, **args: Any) -> None:
        """:meth:`aupdate`, in a sync action."""
        ...

    @abstractmethod
    async def aredraw(self, source: str, **args: Any) -> None:
        """Replace the whole tree by the BSX ``source``, and change the args named with it.

        Only a blok made now (``task.dynamic_live``) has one to replace. A source the server
        cannot make leaves the blok as it was.

        Raises:
            TypeError: If the blok is not one shown from its source.
            RuntimeError: Outside of the ``with`` block.
        """
        ...

    @abstractmethod
    def redraw(self, source: str, **args: Any) -> None:
        """:meth:`aredraw`, in a sync action."""
        ...

    @abstractmethod
    async def __aenter__(self) -> "Live":
        """Show the blok."""
        ...

    @abstractmethod
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """End it where it stands."""
        ...

    @abstractmethod
    def __enter__(self) -> "Live":
        """Show the blok, in a sync action."""
        ...

    @abstractmethod
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """End it where it stands, in a sync action."""
        ...


class LocalLive(Live):
    """What a local task shows live: nobody sees it, so it only logs."""

    def __init__(self, name: str) -> None:
        self.name = name

    async def aupdate(self, **args: Any) -> None:
        """Log which args changed."""
        self.update(**args)

    def update(self, **args: Any) -> None:
        """Log which args changed."""
        logger.debug("live %s: %s", self.name, ", ".join(args))

    async def aredraw(self, source: str, **args: Any) -> None:
        """Log that it is redrawn."""
        self.redraw(source, **args)

    def redraw(self, source: str, **args: Any) -> None:
        """Log that it is redrawn."""
        logger.debug("live %s: redrawn", self.name)

    async def __aenter__(self) -> "LocalLive":
        """Log that it is shown."""
        return self.__enter__()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Nothing to end."""

    def __enter__(self) -> "LocalLive":
        """Log that it is shown."""
        logger.info("live (nobody sees a local task's blok): %s", self.name)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Nothing to end."""


__all__ = ["Live", "LocalLive"]
