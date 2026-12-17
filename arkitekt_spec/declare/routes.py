"""Slots, places and routes (RFC-2): where things must be, and how they move between slots.

A protocol demands slots of the agent bound to it (``sample: Annotated[Slot, Extent(...)]``,
a family ``rack: Slots``); a thing design declares its own (``holder: Annotated[Slot, Pose(...),
Seat(...)]``), demanded of the thing bound to it. A thing parameter says where it must be first (``Annotated[Holder,
At("opentrons.sample")]``). A route parameter (``Annotated[Trajectory, Route("arm",
"opentrons.sample", "microscope.stage")]``) is never an argument: it is bound when it is used::

    with to_stage.moving(holder):
        arm.move_sample(to_stage)

which departs the holder (held until the arm is taught that route), hands the arm its taught
trajectory, and on leaving the block reports it arrived, or, on an exception, that it is unsure.

That is for a move several devices share. An action that takes a trajectory and one thing
*carries* it, and is the whole move: held until it is taught, on the way while it runs, and
in the target slot (or unsure) when it ends::

    @app.action
    def carry(thing: Thing, route: Trajectory) -> None:
        run_trajectory(route.handle)

    arm.carry(holder, to_stage)     # in the workflow
"""

import contextlib
import typing
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass

from arkitekt_spec.declare.geometry import Extent, Seat, Within

if typing.TYPE_CHECKING:
    from arkitekt_spec.declare.task import StateRequirement


#: What types the two arguments of an action that carries (``things.carries_of``).
THING_IDENTIFIER = "@rekuest/thing"
TRAJECTORY_IDENTIFIER = "@rekuest/trajectory"


class Slot:
    """A slot attribute. On a protocol (``Annotated[Slot, Extent(...)]``): the bound agent has a
    slot of that name, at least that big. On a thing (``Annotated[Slot, Pose(...), Seat(...)]``):
    the same of the bound thing, and one made from the design gets it at that pose."""


class Slots:
    """A protocol attribute: the bound agent has a family of slots, ``rack[0]``, ``rack[1]``, …"""


@dataclass(frozen=True)
class At:
    """Where a thing parameter must be before the run: a dependency's slot
    (``'bench.holder'``). Unmet holds the task."""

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
    ids. Passed to an action, it travels as a dict of strings; to one that carries a thing
    (``arm.carry(holder, to_stage)``), as the names the server binds."""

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


class Teaching(dict[str, str]):
    """A teaching action's parameter: the two slots to teach its agent the way between,
    ``from_slot``/``to_slot`` (ids) and ``source``/``target`` (names). Return a
    :class:`Taught`; the server records the route only when the task completes.
    ``Annotated[Teaching, StateRequirement(...)]``: what the agent's own state must hold to
    carry along it, shown before a run. It arrives as a plain dict."""


class Taught(typing.NamedTuple):
    """What a teaching action returns: its own name for the route (handed back when the route
    is used) and, if it can, the poses it passes, each a row-major 4x4 (16 numbers) in its own frame
    (meters, Y up), to draw."""

    handle: str
    points: list[list[float]] | None = None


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


def teaching_of(annotation: object) -> tuple["StateRequirement", ...] | None:
    """For a ``Teaching`` parameter: what the agent's state must hold to carry along it."""
    from arkitekt_spec.declare.task import StateRequirement

    base = unwrap(annotation)
    if not (isinstance(base, type) and issubclass(base, Teaching)):
        return None
    if typing.get_origin(annotation) is not typing.Annotated:
        return ()
    return tuple(m for m in annotation.__metadata__ if isinstance(m, StateRequirement))  # type: ignore[attr-defined]


def at_of(annotation: object) -> At | None:
    """Where a thing parameter must be, if it says."""
    return _meta(annotation, At)


def unwrap(annotation: object) -> object:
    """``Annotated[X, ...]`` → ``X``."""
    if typing.get_origin(annotation) is typing.Annotated:
        return typing.get_args(annotation)[0]
    return annotation


def slot_demand_of(annotation: object) -> tuple[bool, Extent | None] | None:
    """For a protocol or thing attribute: whether it demands a slot family, and what each must
    take (its ``Extent``, or its fit's)."""
    base = unwrap(annotation)
    if base not in (Slot, Slots):
        return None
    fit = _meta(annotation, Within) or _meta(annotation, Seat)
    return base is Slots, _meta(annotation, Extent) or (fit.extent if fit else None)


def trajectory(route: Route, multi: bool) -> Trajectory | MultiRoute:
    """What a route parameter receives when its workflow runs."""
    return MultiRoute(route) if multi else Trajectory(route=route)
