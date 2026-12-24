"""Slots, places and routes (RFC-2): where things must be, and how they move between slots.

A protocol demands slots of the agent bound to it (``sample: Annotated[Slot, Extent(...)]``,
a family ``rack: Slots``); a thing design declares its own (``holder: Annotated[Slot, Pose(...),
Seat(...)]``), demanded of the thing bound to it. A thing parameter says where it must be first (``Annotated[Holder,
At("opentrons.sample")]``). A route parameter (``Annotated[Trajectory, Route("arm",
"opentrons.sample", "microscope.stage")]``) is never an argument: the workflow hands it to the
robot, which moves the thing in its own action. The workflow does not start before the robot
was taught the way (a person in its place needs no teaching)::

    arm.carry(holder, to_stage)     # in the workflow

    @app.action(locks=["motion"])
    def carry(thing: Thing, route: Trajectory) -> None:
        with route.moving(thing):
            run_trajectory(route.handle)

Entering waits until nobody else moves the thing or reaches into either slot. A robot whose
gripper is a slot of its own (``app.slot("gripper", anchor="gripper")``) can take it in two
steps, and gives the source slot back while it carries::

    with route.taking(thing, into="gripper"):
        ...
    with route.putting(thing):
        ...
"""

import contextlib
import typing
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass

from arkitekt_spec.declare.geometry import Extent, Seat, Within

if typing.TYPE_CHECKING:
    from arkitekt_spec.declare.task import StateRequirement


#: What types the arguments of an action that moves things (``things.carries_of``).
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
    named by the workflow's dependency keys. A ``MultiRoute``'s may start or end in a family
    (``'opentrons.rack[*]'``).

    The workflow does not start before ``mover`` was taught it. With ``optional`` it does, and a
    move along it waits until then: for a way the workflow may not need."""

    mover: str
    source: str
    target: str
    optional: bool = False

    def at(self, index: int) -> "Route":
        """This route to (or from) the family member ``index``."""
        return Route(
            self.mover,
            self.source.replace("[*]", f"[{index}]"),
            self.target.replace("[*]", f"[{index}]"),
            self.optional,
        )


class Move(
    contextlib.AbstractContextManager[None],
    contextlib.AbstractAsyncContextManager[None],
    typing.Protocol,
):
    """A block in which a thing is moved, entered with ``with`` or ``async with``."""


class Mover(typing.Protocol):
    """Who moves things along a route it was handed: the runtime, for the robot's action. It
    takes the locks, and says where the thing is."""

    def moving(self, route: "Trajectory", thing: object) -> Move: ...
    def taking(self, route: "Trajectory", thing: object, into: str) -> Move: ...
    def putting(self, route: "Trajectory", thing: object) -> Move: ...


class Trajectory(dict[str, str]):
    """A route parameter of a workflow, and what its mover is handed once it is bound:
    ``handle`` (the mover's own name for it), ``mover``, ``source`` and ``target`` ids. Passed
    to an action, it travels as a dict of strings; to one that takes the thing too
    (``arm.carry(holder, to_stage)``), as the names the server binds."""

    def __init__(
        self,
        *args: object,
        route: Route | None = None,
        **kwargs: str,
    ) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.route = route
        #: The thing it fetches (:meth:`MultiRoute.of`), if it is for that one alone.
        self.thing: object = None
        self._mover: Mover | None = None
        #: Whether the thing being moved may have left its slot (:meth:`stayed`).
        self.left = True

    def moved_by(self, mover: Mover) -> None:
        """Have ``mover`` take the locks and say where things are (the runtime's)."""
        self._mover = mover

    @property
    def handle(self) -> str:
        """The mover's own name for the route (a trajectory), once bound."""
        return self["handle"]

    def stayed(self) -> None:
        """Say, inside :meth:`moving`, :meth:`taking` or :meth:`putting`, that the thing never
        left the slot it was in (the grip failed): it is there, however the block ends."""
        self.left = False

    def _own(self) -> Mover | None:
        if self.route is not None:
            raise TypeError(
                "A robot moves a thing, in its own action: a workflow hands it the thing and "
                "the route (`arm.carry(holder, to_stage)`)."
            )
        self.left = True
        return self._mover

    def taking(self, thing: object, into: str) -> Move:
        """Take ``thing`` out of the route's source slot into one of the robot's own, its
        gripper. Once the block ends it is there, still this task's alone to move, and others
        may reach into the source slot. :meth:`putting` it down may have to wait, with the
        thing in the gripper: :meth:`moving` waits before it grips.

        In an async function, ``async with`` it."""
        mover = self._own()
        return mover.taking(self, thing, into) if mover else contextlib.nullcontext()

    def putting(self, thing: object) -> Move:
        """Put the ``thing`` it took (:meth:`taking`) into the route's target slot: there when
        the block ends, and anyone's to move again."""
        mover = self._own()
        return mover.putting(self, thing) if mover else contextlib.nullcontext()

    @contextlib.contextmanager
    def moving(self, thing: object) -> Iterator["Trajectory"]:
        """Move ``thing`` along this route: on its way from entering (which waits until it may
        be moved), there when the block ends, and unsure if it raises. Without a runtime (a
        test calls the action), only the block."""
        mover = self._own()
        with mover.moving(self, thing) if mover else contextlib.nullcontext():
            yield self

    @contextlib.asynccontextmanager
    async def amoving(self, thing: object) -> AsyncIterator["Trajectory"]:
        """:meth:`moving` in an async function."""
        mover = self._own()
        async with mover.moving(self, thing) if mover else contextlib.nullcontext():
            yield self


class Teaching(dict[str, str]):
    """A teaching action's parameter: the two slots to teach its agent the way between,
    ``from_slot``/``to_slot`` (ids) and ``source``/``target`` (names). Return a
    :class:`Taught`; the server records the route only when the task completes.
    ``Annotated[Teaching, StateRequirement(...)]``: what the agent's own state must hold to
    carry along it, shown before a run. It arrives as a plain dict."""


class Taught(typing.NamedTuple):
    """What a teaching action returns: its own name for the route (handed back when the route
    is used) and, if it can, the poses it passes, each a row-major 4x4 (16 numbers) in its own frame
    (meters, Y up), to draw. Whoever carries by way of a gripper also asks, and keeps with its
    trajectory, where it is clear of the source slot and where it enters the target: there
    :meth:`Trajectory.taking` ends and :meth:`Trajectory.putting` begins."""

    handle: str
    points: list[list[float]] | None = None


class MultiRoute:
    """A family of routes (``Route("arm", "opentrons.sample", "opentrons.rack[*]")``), bound when
    they are used::

        arm.carry(holder, to_rack.free())          # to a free place
        arm.carry(holder, from_rack.of(holder))    # from wherever it is in the rack
        arm.carry(holder, to_rack[3])              # to that very place

    The server picks the place just before the robot sets off, so two moves never get the same."""

    def __init__(self, route: Route) -> None:
        self.route = route

    def __getitem__(self, index: int) -> Trajectory:
        return Trajectory(route=self.route.at(index))

    def free(self) -> Trajectory:
        """The route to a place nothing is in or on its way to, that the thing fits and the
        mover was taught the way to. With none free, the move waits for one."""
        if "[*]" not in self.route.target:
            raise TypeError(
                f"{self.route.target!r} is one place: `free()` is of a family"
            )
        self._one_end(self.route.source, "free")
        return Trajectory(route=self.route)

    def of(self, thing: object) -> Trajectory:
        """The route from the place ``thing`` is in now, for moving that thing."""
        if "[*]" not in self.route.source:
            raise TypeError(
                f"{self.route.source!r} is one place: `of(thing)` is of a family"
            )
        self._one_end(self.route.target, "of")
        trajectory = Trajectory(route=self.route)
        trajectory.thing = thing
        return trajectory

    def _one_end(self, other: str, method: str) -> None:
        if "[*]" in other:
            raise TypeError(
                f"`{method}` leaves {other!r} open too: a route has one family"
            )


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
