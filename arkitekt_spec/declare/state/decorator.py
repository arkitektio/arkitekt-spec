"""Register a class as a state of an app."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import (
    TYPE_CHECKING,
    Literal,
    TypeVar,
    get_type_hints,
    overload,
)

from fieldz import Field, fields

from arkitekt_spec.actions import (
    PortKind,
    ReturnPortInput,
    StateDefinitionInput,
    StateImplementationInput,
)
from arkitekt_spec.declare.structures.registry import StructureRegistry

if TYPE_CHECKING:
    from arkitekt_spec.declare.app import AppRegistry

T = TypeVar("T")


def refuse_memory_structures(state: str, ports: Iterable[ReturnPortInput]) -> None:
    """A memory structure lives as long as the workflow it was made in, a state for as long
    as its agent: the state would be left with a reference to nothing.

    Raises:
        TypeError: If a port is a memory structure, or contains one.
    """

    def in_memory(port: ReturnPortInput) -> bool:
        return port.kind == PortKind.MEMORY_STRUCTURE or any(
            in_memory(child) for child in port.children or ()
        )

    held = [port.key for port in ports if in_memory(port)]
    if held:
        raise TypeError(
            f"The state '{state}' cannot contain memory structures ({', '.join(held)}): they "
            "live only as long as the workflow they were made in. Keep the object in the "
            "app's context and return it from an action."
        )


def inspect_state(
    cls: type[T], name: str, structure_registry: StructureRegistry
) -> StateImplementationInput:
    """The schema of a state class, its ports built against ``structure_registry``."""
    from arkitekt_spec.declare.definition.define import convert_object_to_returnport

    ports: list[ReturnPortInput] = []

    try:
        resolved_hints = get_type_hints(cls, include_extras=True)
    except Exception:
        resolved_hints = {}

    for field in fields(cls):  # type: ignore
        type_ = resolved_hints.get(field.name) or field.type or field.annotated_type
        if type_ is None:
            raise ValueError(
                f"Field {field.name} has no type annotation. Please add a type annotation."
            )

        port = convert_object_to_returnport(
            cls=type_,
            key=field.name,
            description=field.description or field.metadata.get("description", None),
            validators=field.metadata.get("validators", None),
            label=field.metadata.get("label", None),
            default=field.default if field.default != Field.MISSING else None,
            registry=structure_registry,
        )
        ports.append(port)

    refuse_memory_structures(name, ports)
    return StateImplementationInput(
        interface=name,
        definition=StateDefinitionInput(ports=tuple(ports), name=name),
    )


@overload
def declare_state(
    cls: type[T],
    /,
    *,
    name: str | None = None,
    required_locks: list[str] | None = None,
    persist: Literal["synchronous"] | float | None = None,
    registry: "AppRegistry",
    structure_reg: StructureRegistry | None = None,
) -> type[T]: ...


@overload
def declare_state(
    cls: None = None,
    /,
    *,
    name: str | None = None,
    required_locks: list[str] | None = None,
    persist: Literal["synchronous"] | float | None = None,
    registry: "AppRegistry",
    structure_reg: StructureRegistry | None = None,
) -> Callable[[type[T]], type[T]]: ...


def declare_state(
    cls: type[T] | None = None,
    /,
    *,
    name: str | None = None,
    required_locks: list[str] | None = None,
    persist: Literal["synchronous"] | float | None = None,
    registry: "AppRegistry",
    structure_reg: StructureRegistry | None = None,
) -> type[T] | Callable[[type[T]], type[T]]:
    """Declare a class as an observable state of an app.

    The implementation behind ``@app.state``. Distinct from
    :class:`~arkitekt_spec.declare.declare.DeclaredAgentState`, which is a *dependency on another
    agent's* state -- this declares one the app owns itself.

    The class is made a dataclass if it is not one, its schema is inspected
    against the app's structures, and the app registry records it under the
    given name with its rules. The class itself is returned unchanged: it is
    the *app* that knows it as a state, so one class can be a state of any
    number of apps. An instance becomes evented when an agent adopts it (see
    :func:`~arkitekt_runtime.state.observable.evented`).

    Args:
        *function: Class to decorate when used as ``@state`` without
            parentheses.
        name: Explicit exported state name. Defaults to the class name.
        required_locks: Locks every action taking this state holds (added to its
            inferred locks), so no two actions command it at once. They do not
            guard writes: managers and background hooks change the state freely.
        persist: Keep its last value on disk, so a startup hook of the next run can
            take it as ``old: ThisState | None``: ``"synchronous"`` for every change
            (an fsync on the event loop), or a period in seconds. ``None`` keeps nothing,
            and such a state cannot be taken by a startup hook.
        registry: The app registry the state is recorded in.
        structure_reg: Structure registry used while inspecting the state
            schema. Defaults to the app registry's.

    Returns:
        The decorated class, or a decorator configured with the provided
        metadata.

    Raises:
        ValueError: If more than one class is passed at once.

    Reached through ``AppRegistry.state``; call it directly only with
    ``registry=``.

    Examples:
        Register a state class that is observable by the runtime::

            @app.state(name="camera_state", required_locks=["camera"])
            class CameraState:
                connected: bool = False
                exposure_ms: float = 10.0
    """
    structure_registry = structure_reg or registry.structure_registry

    def wrapper(cls: type[T]) -> type[T]:
        # Ensure it's a dataclass
        try:
            fields(cls)
        except TypeError:
            cls = dataclass(cls)

        interface = cls.__name__ if name is None else name
        registry.register_state(
            cls,
            inspect_state(cls, interface, structure_registry),
            structure_registry,
            required_locks=required_locks,
            persist=persist,
        )
        return cls

    return wrapper(cls) if cls is not None else wrapper
