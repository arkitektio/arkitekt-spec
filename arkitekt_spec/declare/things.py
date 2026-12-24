"""Things (RFC-2): physical things an action depends on, a holder, a bench, a vibratome.

``@thing`` (or ``declare_thing``) makes a protocol: annotate an action's parameter with it, and whoever
runs the action binds a real thing (an agent of kind THING). Its design is shown when
binding; its slots are demanded of it. A thing sits only in a slot of an agent or of another
thing (``holder.place(on=..., slot=...)``); a room holds only frames, placed by a person.
"""

import inspect
import typing
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from typing import TypeVar

from arkitekt_spec.actions import (
    AgentDependencyInput,
    AgentSlotInput,
    ArgPortInput,
    DescriptorOperator,
    ImplementationInput,
    PlaceRequirementInput,
    PortKind,
    RequiresInput,
    RouteDeclarationInput,
    RouteStateRequirementInput,
    TeachingInput,
    ThingDesignInput,
    ThingSourceDesignInput,
)
from arkitekt_spec.declare.blok.origin import declared_at
from arkitekt_spec.declare.definition.demands import demand
from arkitekt_spec.declare.geometry import Extent, Pose, Seat, Within
from arkitekt_spec.declare.locks import Lock
from arkitekt_spec.declare.markers import PROTOCOL, marker_of, stamp
from arkitekt_spec.declare.routes import (
    THING_IDENTIFIER,
    TRAJECTORY_IDENTIFIER,
    Slot,
    Slots,
    Taught,
    Trajectory,
    at_of,
    route_of,
    teaching_of,
    unwrap,
)
from arkitekt_spec.declare.stamps import ProtocolMark

#: The app every thing's builtins belong to (the server's).
THING_APP = "rekuest.thing"

T = TypeVar("T")


@dataclass(frozen=True)
class Vendor:
    """Order it."""

    name: str
    part: str | None = None


class Thing:
    """What every thing does: say where it is now."""

    @property
    def id(self) -> str:
        """Its id, for the action that carries it; a workflow only names it."""
        raise NotImplementedError

    @property
    def moving(self) -> Lock:
        """For a workflow: nobody else moves it for a block. What the run calls and hands it to
        may, one after the other::

            with holder.moving:
                arm.carry(holder, to_stage)
                microscope.image()
                arm.carry(holder, back)

        A robot's action moves it with ``route.moving(thing)`` instead."""
        raise NotImplementedError

    @demand(app=THING_APP, key="place", match_ports=False)
    def place(self, on: str, slot: str) -> None:
        """Say where it is: in the slot ``slot`` of ``on`` (an agent's or a thing's id)."""
        ...


def thing(
    *,
    label: str | None = None,
    reference: str | None = None,
    source: Vendor | None = None,
    footprint: Extent | None = None,
) -> Callable[[type[T]], type[T]]:
    """Declare a subclass of :class:`Thing` as a thing an action depends on: what must hold
    of it, not how it looks (a real one's look is its own).

    Its docstring is its description, part of its design.

    Args:
        label: Filters pickers ('holder').
        reference: One way to make it: the name of a scene blok the app registers
            (``app.blok``), its parts to make marked ``<Printable file=...>``. Shown only.
        source: Where to order one: ``Vendor(...)``.
        footprint: The box it takes, its origin the base centre.

    Its ``Slot`` attributes are its slots, each with its pose in its frame and its fit
    (``holder: Annotated[Slot, Pose(y="90 cm"), Seat(SBS, "0.5 mm")]``): the thing bound to
    it must have them (by name, at least that big), and one made from it gets them.

    Examples:
        ::

            @thing(label="holder", source=Vendor("Thorlabs", "SBS-H1"))
            class Holder(Thing):
                '''SBS plate holder for the gripper.'''

            @thing(label="bench", reference="bench_reference")
            class Bench(Thing):
                '''Where the holder waits.'''
                left: Annotated[Slot, Pose(y="90 cm"), Seat(SBS, "0.5 mm")]

            @app.workflow
            def load(
                bench: Bench,
                holder: Annotated[Holder, At("bench.left")],
                arm: Arm,
                to_stage: Annotated[Trajectory, Route("arm", "bench.left", "scope.stage")],
            ) -> None:
                arm.carry(holder, to_stage)
    """
    at = declared_at()

    def decorate(cls: type[T]) -> type[T]:
        if not issubclass(cls, Thing):
            raise TypeError(f"{cls.__qualname__} is a thing: subclass Thing")
        slots = _design_slots(cls)
        # Each set only when given: the declaration is dumped exclude_unset.
        design = ThingDesignInput(label=label)
        if reference is not None:
            design = design.model_copy(update={"reference": reference})
        if source is not None:
            source_design = ThingSourceDesignInput(vendor=source.name, part=source.part)
            design = design.model_copy(update={"source": source_design})
        if footprint:
            design = design.model_copy(
                update={"footprint": (footprint.x, footprint.y, footprint.z)}
            )
        if slots:
            design = design.model_copy(update={"slots": slots})
        stamp(
            cls,
            PROTOCOL,
            ProtocolMark(app=THING_APP, declared_at=at, thing=design),
            same=lambda old, new: old == new,
        )
        return cls

    return decorate


def _design_slots(cls: type) -> tuple[AgentSlotInput, ...]:
    """A thing class's ``Slot`` attributes, as the design's slots (a ``Slots`` family is only
    demanded: one made from the design gets none)."""
    found: list[AgentSlotInput] = []
    for name, annotation in typing.get_type_hints(cls, include_extras=True).items():
        if name.startswith("_") or unwrap(annotation) is not Slot:
            continue
        metadata = getattr(annotation, "__metadata__", ())
        pose = next((m for m in metadata if isinstance(m, Pose)), None)
        fit = next((m for m in metadata if isinstance(m, (Within, Seat))), None)
        if pose is None:
            raise TypeError(
                f"{cls.__qualname__}.{name}: a thing's slot has its pose in the thing's frame "
                "(`Annotated[Slot, Pose(...), ...]`)"
            )
        found.append(
            AgentSlotInput(
                name=name,
                affine_matrix=pose.matrix(),
                extent=(fit.extent.x, fit.extent.y, fit.extent.z) if fit else None,
                seat_tolerance=fit.tolerance if isinstance(fit, Seat) else None,
            )
        )
    return tuple(found)


def declare_thing(
    name: str,
    *,
    description: str | None = None,
    label: str | None = None,
    reference: str | None = None,
    source: Vendor | None = None,
    footprint: Extent | None = None,
) -> type[Thing]:
    """``@thing`` on a class made here: ``Holder = declare_thing("holder", ...)``."""
    if not name.isidentifier():
        raise ValueError(f"A thing's name is an identifier: {name!r} is not one")
    caller = inspect.stack()[1].frame.f_globals.get("__name__", __name__)
    cls = type(name, (Thing,), {"__doc__": description, "__module__": caller})
    return thing(label=label, reference=reference, source=source, footprint=footprint)(
        cls
    )


def check_references(
    implementation: ImplementationInput, scene_bloks: Collection[str]
) -> None:
    """Refuse a thing design whose ``reference`` is not one of the app's scene bloks."""
    for dependency in implementation.dependencies or ():
        name = dependency.thing.reference if dependency.thing else None
        if name is not None and name not in scene_bloks:
            raise ValueError(
                f"The thing '{dependency.key}' names the reference {name!r}: register a "
                f'scene blok of that name (app.blok({name!r}, \'<Blok kind="agent" '
                f'context="scene">...\'))'
            )


__all__ = [
    "THING_APP",
    "Thing",
    "Vendor",
    "declare_thing",
    "thing",
    "check_references",
]


def _place(place: str) -> tuple[str, str]:
    """``"opentrons.tips"`` → ``("opentrons", "tips")``."""
    owner, _, slot = place.partition(".")
    if not owner or not slot:
        raise ValueError(
            f"A place is '<dependency>.<slot>' or 'self.<slot>': {place!r} is none"
        )
    return owner, slot


def _annotations(function: object) -> dict[str, object]:
    try:
        return typing.get_type_hints(function, include_extras=True)
    except Exception:
        return {
            k: p.annotation
            for k, p in inspect.signature(function).parameters.items()  # type: ignore[arg-type]
        }


@dataclass(frozen=True)
class Places:
    """What an implementation's places may name: its dependencies' slots, and (``self``) its
    own agent's. A plain action names only its own."""

    interface: str
    dependencies: frozenset[str]
    workflow: bool

    def check(self, what: str, place: str) -> tuple[str, str]:
        owner, slot = _place(place)
        if owner == "self":
            return owner, slot
        if not self.workflow:
            reason = "but a plain action names only its own slots ('self.<slot>')"
        elif owner in self.dependencies:
            return owner, slot
        else:
            reason = "neither a dependency of it nor `self` (a room is never named: depend on a thing that has the slot)"
        raise ValueError(f"{self.interface}: {what} names {place!r}, {reason}")


def refuse_slot_parameters(function: object, interface: str) -> None:
    """A slot is a protocol's or a thing's attribute, never a parameter."""
    for key, annotation in _annotations(function).items():
        if unwrap(annotation) in (Slot, Slots):
            raise ValueError(
                f"{interface}: {key!r} is a slot parameter; a slot is a protocol's or a thing's "
                "attribute: depend on a thing that has it (`bench: Bench`, `At('bench.holder')`)"
            )


def place_requires_of(
    function: object, places: Places
) -> tuple[PlaceRequirementInput, ...]:
    """Where its things must be: ``At`` on their parameters."""
    found: list[PlaceRequirementInput] = []
    for key, annotation in _annotations(function).items():
        if (where := at_of(annotation)) is None:
            continue
        if key not in places.dependencies:
            raise ValueError(
                f"{places.interface}: At marks {key!r}, which is not a thing it depends on"
            )
        owner, slot = places.check(f"At on {key!r}", where.place)
        found.append(
            PlaceRequirementInput(kind="AT", thing=key, owner=owner, slot=slot)
        )
    return tuple(found)


def routes_of(function: object, places: Places) -> tuple[RouteDeclarationInput, ...]:
    """The route parameters of ``function``, each over its own places."""
    found: list[RouteDeclarationInput] = []
    for key, annotation in _annotations(function).items():
        if (declared := route_of(annotation)) is None:
            continue
        route, multi = declared
        if not places.workflow:
            raise ValueError(
                f"{places.interface}: a route ({key!r}) moves things, which only a workflow does"
            )
        if route.mover not in places.dependencies:
            raise ValueError(
                f"{places.interface}: route {key!r} is carried by {route.mover!r}, not a dependency"
            )
        for place in (route.source, route.target):
            places.check(f"route {key!r}", place)
        if multi != ("[*]" in route.source + route.target):
            raise ValueError(
                f"{places.interface}: route {key!r}: a MultiRoute, and only one, names a family ('rack[*]')"
            )
        declaration = RouteDeclarationInput(
            key=key,
            mover=route.mover,
            source=route.source,
            target=route.target,
            multi=multi,
        )
        # Only when set: the declaration is dumped exclude_unset.
        if route.optional:
            declaration = declaration.model_copy(update={"optional": True})
        found.append(declaration)
    return tuple(found)


def refuse_unpicked(
    interface: str,
    dependencies: Iterable[AgentDependencyInput],
    requirements: Iterable[PlaceRequirementInput],
    routes: Iterable[RouteDeclarationInput],
) -> None:
    """A person picks the one agent a place is on, and the one that carries along a route:
    another that offers the same is not where the thing is, nor taught the way."""
    named = {requirement.owner for requirement in requirements}
    for route in routes:
        named |= {route.mover, _place(route.source)[0], _place(route.target)[0]}
    for dependency in dependencies:
        if not dependency.slots and dependency.key not in named:
            continue
        if (
            dependency.auto_resolvable
            or (dependency.min_viable_instances or 0) > 1
            or (dependency.max_viable_instances or 1) > 1
        ):
            raise ValueError(
                f"{interface}: {dependency.key!r} has slots or is part of a route, so it is one "
                "agent that whoever runs it picks: drop auto_resolvable, min and max"
            )


def teaches_of(function: object, interface: str) -> TeachingInput | None:
    """Its ``Teaching`` parameter: it teaches its agent the route between two slots."""
    hints = _annotations(function)
    found = {
        key: requires
        for key, annotation in hints.items()
        if key != "return" and (requires := teaching_of(annotation)) is not None
    }
    if not found:
        return None
    if len(found) > 1:
        raise ValueError(f"{interface}: it teaches one route, not {', '.join(found)}")
    if hints.get("return") is not Taught:
        raise ValueError(
            f"{interface}: a teaching action returns Taught(handle, points)"
        )
    ((key, requires),) = found.items()
    return TeachingInput(
        port=key,
        requires=tuple(
            RouteStateRequirementInput.model_validate(r.model_dump()) for r in requires
        ),
    )


#: The descriptor of a thing: its design's label.
LABEL = "@rekuest/label"


@dataclass(frozen=True)
class Carries:
    """The parameters of an action that moves things: the things, each with the one label it must
    have (``plate: Plate``) if any, and the routes."""

    things: dict[str, str | None]
    routes: frozenset[str]

    def port(
        self, key: str, label: str | None = None, description: str | None = None
    ) -> ArgPortInput | None:
        """The argument ``key`` as its port, if it is one of them."""
        if key in self.things:
            wanted = self.things[key]
            only = RequiresInput(
                key=LABEL, operator=DescriptorOperator.EQUALS, value=wanted
            )
            return ArgPortInput(
                key=key,
                kind=PortKind.STRUCTURE,
                identifier=THING_IDENTIFIER,
                label=label,
                nullable=False,
                description=description or "A thing it moves.",
                requires=(only,) if wanted else None,
            )
        if key not in self.routes:
            return None
        return ArgPortInput(
            key=key,
            kind=PortKind.MODEL,
            identifier=TRAJECTORY_IDENTIFIER,
            label=label,
            nullable=False,
            description=description or "The route it moves it along.",
            # `handle` is the server's to fill, when it can be used.
            children=tuple(
                ArgPortInput(key=part, kind=PortKind.STRING, nullable=part == "handle")
                for part in ("handle", "mover", "source", "target")
            ),
        )


def carries_of(function: object) -> Carries | None:
    """What an action moves, and along what: it takes ``Trajectory`` and ``Thing`` arguments.
    What it does with them is its own business (``with route.moving(thing)``)."""
    hints = {
        key: (annotation, base)
        for key, annotation in _annotations(function).items()
        if key != "return" and isinstance(base := unwrap(annotation), type)
    }
    routes = frozenset(
        key
        for key, (annotation, base) in hints.items()
        if issubclass(base, Trajectory) and route_of(annotation) is None
    )
    things: dict[str, str | None] = {}
    for key, (_, base) in hints.items():
        if issubclass(base, Thing):
            mark = marker_of(base, PROTOCOL)
            things[key] = mark.thing.label if mark is not None and mark.thing else None
    return Carries(things, routes) if routes and things else None
