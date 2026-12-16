"""Things (RFC-2): physical things an action depends on, a holder, a bench, a vibratome.

``@thing`` (or ``declare_thing``) makes a protocol: annotate an action's parameter with it, and whoever
runs the action binds a real thing (an agent of kind THING). Its design is shown when
binding, never matched. ``holder.place(...)`` reports where it is now.
"""

import inspect
import typing
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypeVar

from arkitekt_spec.actions import (
    ImplementationInput,
    PlaceRequirementInput,
    RouteDeclarationInput,
    SlotParamInput,
    ThingDesignInput,
    ThingSourceDesignInput,
)
from arkitekt_spec.declare.blok.origin import declared_at
from arkitekt_spec.declare.definition.demands import demand
from arkitekt_spec.declare.geometry import Extent, footprint_of
from arkitekt_spec.declare.markers import PROTOCOL, stamp
from arkitekt_spec.declare.routes import at_of, route_of, slot_param_of
from arkitekt_spec.declare.stamps import ProtocolMark

if TYPE_CHECKING:
    from arkitekt_spec.declare.app import AssetDeclaration

#: The app every thing's builtins belong to (the server's).
THING_APP = "rekuest.thing"

T = TypeVar("T")


@dataclass(frozen=True)
class Print:
    """Print it from this: an https link or a ``sha256:`` ref."""

    file: str


@dataclass(frozen=True)
class Vendor:
    """Order it."""

    name: str
    part: str | None = None


class Thing:
    """What every thing does: say where it is now."""

    @demand(app=THING_APP, key="place", match_ports=False)
    def place(
        self,
        room: str | None = None,
        slot: str | None = None,
        on: str | None = None,
        pose: list[list[float]] | None = None,
    ) -> None:
        """Say where it is: in a slot of ``on`` (an agent's id) or of the room, on an agent, or at a pose."""
        ...

    @demand(app=THING_APP, key="depart", match_ports=False)
    def depart(self, mover: str, source: str, target: str) -> dict[str, str]:
        """It is carried along a route of the calling workflow; returns the mover's trajectory.
        Called by ``route.moving(thing)``."""
        ...

    @demand(app=THING_APP, key="arrive", match_ports=False)
    def arrive(self) -> None:
        """The move it departed on succeeded."""
        ...

    @demand(app=THING_APP, key="unsure", match_ports=False)
    def unsure(self, reason: str | None = None) -> None:
        """The move it departed on failed."""
        ...


def thing(
    *,
    label: str | None = None,
    model: str | None = None,
    source: Print | Vendor | None = None,
    footprint: Extent | None = None,
) -> Callable[[type[T]], type[T]]:
    """Declare a subclass of :class:`Thing` as a thing an action depends on.

    Its docstring is its description, part of its design.

    Args:
        label: Filters pickers ('holder').
        model: How it looks: the name of a 3D model asset the app registers, or a
            ``sha256:`` ref.
        source: How to get one: ``Print(...)`` or ``Vendor(...)``.
        footprint: The box it takes, checked against the slots it goes in.

    Examples:
        ::

            @thing(label="holder", model="holder", source=Vendor("Thorlabs", "SBS-H1"))
            class Holder(Thing):
                '''SBS plate holder for the gripper.'''

            @app.workflow
            def load(
                holder: Annotated[Holder, At("bench.left")],
                arm: Arm,
                to_stage: Annotated[Trajectory, Route("arm", "bench.left", "scope.stage")],
            ) -> None:
                with to_stage.moving(holder):
                    arm.move_sample(to_stage)
    """
    design = ThingDesignInput(
        label=label,
        model=model,
        source=(
            ThingSourceDesignInput(print=source.file)
            if isinstance(source, Print)
            else ThingSourceDesignInput(vendor=source.name, part=source.part)
            if isinstance(source, Vendor)
            else None
        ),
        # Only when set: the declaration is dumped exclude_unset.
        **({"footprint": (footprint.x, footprint.y, footprint.z)} if footprint else {}),
    )
    at = declared_at()

    def decorate(cls: type[T]) -> type[T]:
        if not issubclass(cls, Thing):
            raise TypeError(f"{cls.__qualname__} is a thing: subclass Thing")
        stamp(
            cls,
            PROTOCOL,
            ProtocolMark(app=THING_APP, declared_at=at, thing=design),
            same=lambda old, new: old == new,
        )
        return cls

    return decorate


def declare_thing(
    name: str,
    *,
    description: str | None = None,
    label: str | None = None,
    model: str | None = None,
    source: Print | Vendor | None = None,
    footprint: Extent | None = None,
) -> type[Thing]:
    """``@thing`` on a class made here: ``Holder = declare_thing("holder", ...)``."""
    if not name.isidentifier():
        raise ValueError(f"A thing's name is an identifier: {name!r} is not one")
    caller = inspect.stack()[1].frame.f_globals.get("__name__", __name__)
    cls = type(name, (Thing,), {"__doc__": description, "__module__": caller})
    return thing(label=label, model=model, source=source, footprint=footprint)(cls)


def with_model_refs(
    implementation: ImplementationInput, assets: Mapping[str, "AssetDeclaration"]
) -> ImplementationInput:
    """``implementation`` with each thing's ``model`` asset name replaced by its ref, and its
    footprint read from the model when none was given."""
    dependencies = implementation.dependencies or ()
    if not any(d.thing and d.thing.model for d in dependencies):
        return implementation
    resolved = []
    for dependency in dependencies:
        model = dependency.thing.model if dependency.thing else None
        if dependency.thing is None or model is None or model.startswith("sha256:"):
            resolved.append(dependency)
            continue
        asset = assets.get(model)
        if asset is None:
            raise ValueError(
                f"The thing '{dependency.key}' names the model {model!r}: register it "
                f"with app.register_asset({model!r}, ...) or give its 'sha256:' ref"
            )
        update: dict[str, object] = {"model": asset.ref}
        if dependency.thing.footprint is None and asset.path is not None:
            update["footprint"] = footprint_of(asset.path)
        thing = dependency.thing.model_copy(update=update)
        resolved.append(dependency.model_copy(update={"thing": thing}))
    return implementation.model_copy(update={"dependencies": tuple(resolved)})


__all__ = [
    "THING_APP",
    "Print",
    "Thing",
    "Vendor",
    "declare_thing",
    "thing",
    "with_model_refs",
]


def _place(place: str) -> tuple[str, str | None]:
    """``"opentrons.tips"`` → ``("opentrons", "tips")``; a slot param ``"bench"`` → ``("bench", None)``."""
    owner, dot, slot = place.partition(".")
    if not owner or (dot and not slot):
        raise ValueError(
            f"A place is '<dependency>.<slot>', 'self.<slot>' or a slot param: {place!r} is none"
        )
    return owner, slot or None


def filled(place: str, label: str) -> PlaceRequirementInput:
    """The slot ``place`` is filled with ``label`` ('tips'): a dependency's
    (``'opentrons.tips'``), the action's own (``'self.tips'``), or a slot param (``'bench'``)."""
    owner, slot = _place(place)
    return PlaceRequirementInput(kind="FILLED", owner=owner, slot=slot, label=label)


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
    """What an implementation's places may name: its dependencies, its slot params, and
    (``self``) its own agent's slots. A plain action names only its own."""

    interface: str
    dependencies: frozenset[str]
    slot_params: frozenset[str]
    workflow: bool

    def check(self, what: str, place: str) -> tuple[str, str | None]:
        owner, slot = _place(place)
        if slot is None:
            if owner in self.slot_params:
                return owner, slot
            reason = "not a slot param of it (an `Annotated[Slot, ...]` parameter)"
        elif owner == "self":
            return owner, slot
        elif not self.workflow:
            reason = "but a plain action names only its own slots ('self.<slot>')"
        elif owner in self.dependencies:
            return owner, slot
        else:
            reason = "neither a dependency of it nor `self`; a room is never named, a slot param is picked"
        raise ValueError(f"{self.interface}: {what} names {place!r}, {reason}")


def slot_params_of(
    function: object, interface: str, workflow: bool
) -> tuple[SlotParamInput, ...]:
    """Its ``Annotated[Slot, ...]`` parameters: slots a person picks when assigning it."""
    found: list[SlotParamInput] = []
    for key, annotation in _annotations(function).items():
        if (param := slot_param_of(annotation)) is None:
            continue
        if not workflow:
            raise ValueError(
                f"{interface}: a slot param ({key!r}) is for routes and requirements, which only a workflow has"
            )
        (extent,) = param
        found.append(
            SlotParamInput(
                key=key, extent=(extent.x, extent.y, extent.z) if extent else None
            )
        )
    return tuple(found)


def place_requires_of(
    function: object,
    places: Places,
    declared: tuple[PlaceRequirementInput, ...] = (),
) -> tuple[PlaceRequirementInput, ...]:
    """Where its things must be (``At`` on their parameters), and its ``place_requires``."""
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
    for requirement in declared:
        place = requirement.owner + (f".{requirement.slot}" if requirement.slot else "")
        places.check("place_requires", place)
        found.append(requirement)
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
        found.append(
            RouteDeclarationInput(
                key=key,
                mover=route.mover,
                source=route.source,
                target=route.target,
                multi=multi,
            )
        )
    return tuple(found)
