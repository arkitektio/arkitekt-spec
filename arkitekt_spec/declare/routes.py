"""Slots, places and routes (RFC-2): where things must be, and how they move between slots.

A protocol demands slots of the agent bound to it (``sample: Annotated[Slot, Extent(...)]``,
a family ``rack: Slots``). A thing parameter says where it must be first (``Annotated[Holder,
At("opentrons.sample")]``). A route parameter (``Annotated[Trajectory, Route("arm",
"opentrons.sample", "microscope.stage")]``) is never an argument: it is bound when it is used::

    with to_stage.moving(holder):
        arm.move_sample(to_stage)

which departs the holder (held until the arm is taught that route), hands the arm its taught
trajectory, and on leaving the block reports it arrived, or, on an exception, that it is unsure.
"""

import contextlib
import typing
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass

from arkitekt_spec.declare.geometry import Extent


class Slot:
    """A slot (``Annotated[Slot, Extent(...)]``: one that takes something this big).

    On a protocol, an attribute: the agent bound to it has a slot of that name. On a workflow, a
    parameter: a person picks one when assigning it (never picked for them), one that fits what
    goes there (``At("bench")``). The workflow receives it with that key.
    """

    def __init__(self, key: str) -> None:
        self.key = key

    def __repr__(self) -> str:
        return f"Slot({self.key!r})"


class Slots:
    """A protocol attribute: the bound agent has a family of slots, ``rack[0]``, ``rack[1]``, …"""


@dataclass(frozen=True)
class At:
    """Where a thing parameter must be before the run: a slot parameter (``'bench'``) or a
    dependency's slot (``'opentrons.sample'``). Unmet holds the task."""

    place: str


@dataclass(frozen=True)
class Route:
    """A route parameter's declaration: ``mover`` carries from ``source`` to ``target``, each
    named by the workflow's dependency keys. A ``MultiRoute``'s may end in a family
    (``'opentrons.rack[*]'``)."""

    mover: str
    source: str
    target: str

    def at(self, index: int) -> "Route":
        """This route to (or from) the family member ``index``."""
        return Route(
            self.mover,
            self.source.replace("[*]", f"[{index}]"),
            self.target.replace("[*]", f"[{index}]"),
        )


class _Thing(typing.Protocol):
    """A bound thing dependency, as a route sees it."""

    def depart(self, mover: str, source: str, target: str) -> dict[str, str]: ...
    def arrive(self) -> None: ...
    def unsure(self, reason: str | None = None) -> None: ...


class Trajectory(dict[str, str]):
    """A route parameter of a workflow, and what its mover is handed once it is bound:
    ``handle`` (the mover's own name for it), ``mover``, ``source``, ``target`` and ``thing``
    ids. Passed to an action, it travels as a dict of strings."""

    def __init__(
        self, *args: object, route: Route | None = None, **kwargs: str
    ) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.route = route

    @property
    def handle(self) -> str:
        """The mover's own name for the route (a trajectory), once bound."""
        return self["handle"]

    def _bound(self, values: dict[str, str]) -> None:
        self.clear()
        self.update(values)

    def _route(self) -> Route:
        if self.route is None:
            raise RuntimeError("Only a workflow's route parameter moves things.")
        return self.route

    @contextlib.contextmanager
    def moving(self, thing: object) -> Iterator["Trajectory"]:
        """Move ``thing`` along this route: bound on entering (held until it is taught), it
        arrives when the block ends, and is unsure if it raises."""
        route, moved = self._route(), typing.cast(_Thing, thing)
        self._bound(
            moved.depart(mover=route.mover, source=route.source, target=route.target)
        )
        try:
            yield self
        except Exception as error:
            moved.unsure(reason=str(error) or type(error).__name__)
            raise
        moved.arrive()

    @contextlib.asynccontextmanager
    async def amoving(self, thing: object) -> AsyncIterator["Trajectory"]:
        """:meth:`moving` in an async workflow."""
        route, moved = self._route(), typing.cast(typing.Any, thing)
        self._bound(
            await moved.depart.acall(
                mover=route.mover, source=route.source, target=route.target
            )
        )
        try:
            yield self
        except Exception as error:
            await moved.unsure.acall(reason=str(error) or type(error).__name__)
            raise
        await moved.arrive.acall()


class MultiRoute:
    """A family of routes (``Route("arm", "opentrons.sample", "opentrons.rack[*]")``): ``racks[i]``
    is the route to member ``i``, bound when it is used."""

    def __init__(self, route: Route) -> None:
        self.route = route

    def __getitem__(self, index: int) -> Trajectory:
        return Trajectory(route=self.route.at(index))


_M = typing.TypeVar("_M")


def _meta(annotation: object, kind: type[_M]) -> _M | None:
    if typing.get_origin(annotation) is not typing.Annotated:
        return None
    return next((m for m in annotation.__metadata__ if isinstance(m, kind)), None)  # type: ignore[attr-defined]


def route_of(annotation: object) -> tuple[Route, bool] | None:
    """The route a parameter declares, and whether it is a family (``MultiRoute``)."""
    route = _meta(annotation, Route)
    if route is None:
        return None
    base = typing.get_args(annotation)[0]
    if base is MultiRoute:
        return route, True
    if isinstance(base, type) and issubclass(base, Trajectory):
        return route, False
    raise TypeError("A Route annotates a Trajectory or a MultiRoute parameter.")


def at_of(annotation: object) -> At | None:
    """Where a thing parameter must be, if it says."""
    return _meta(annotation, At)


def unwrap(annotation: object) -> object:
    """``Annotated[X, ...]`` → ``X``."""
    if typing.get_origin(annotation) is typing.Annotated:
        return typing.get_args(annotation)[0]
    return annotation


def slot_param_of(annotation: object) -> tuple[Extent | None] | None:
    """For a workflow parameter: whether it is a slot a person picks, and what it must take."""
    base = unwrap(annotation)
    if base is Slots:
        raise TypeError(
            "A family of slots is a protocol's (`Slots`), never a parameter."
        )
    if base is not Slot:
        return None
    return (_meta(annotation, Extent),)


def slot_demand_of(annotation: object) -> tuple[bool, Extent | None] | None:
    """For a protocol attribute: whether it demands a slot family, and what each must take."""
    base = unwrap(annotation)
    if base not in (Slot, Slots):
        return None
    return base is Slots, _meta(annotation, Extent)


def trajectory(route: Route, multi: bool) -> Trajectory | MultiRoute:
    """What a route parameter receives when its workflow runs."""
    return MultiRoute(route) if multi else Trajectory(route=route)
