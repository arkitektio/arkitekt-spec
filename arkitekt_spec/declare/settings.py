"""Settings asked for by annotation: ``key: Annotated[str, Setting(key="openai_api_key")]``."""

import typing
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from arkitekt_spec.manifest import Setting

if TYPE_CHECKING:
    from arkitekt_spec.declare.app import AppRegistry


@runtime_checkable
class SettingsSource(Protocol):
    """A bound app that holds the run's settings (arkitekt's Runtime, a served app)."""

    @property
    def settings(self) -> Mapping[str, str | None]:
        """Each declared setting's value, by key; None when unset and optional."""
        ...


def setting_of(annotation: object) -> Setting | None:
    """The Setting an ``Annotated`` annotation carries, if any."""
    if typing.get_origin(annotation) is not typing.Annotated:
        return None
    for meta in getattr(annotation, "__metadata__", ()):
        if isinstance(meta, Setting):
            return meta
    return None


def settings_of(functions: typing.Iterable[Any]) -> list[Setting]:
    """The settings the functions ask for, one per key, sorted.

    Raises:
        ValueError: If two parameters declare one key differently.
    """
    merged: dict[str, Setting] = {}
    for function in functions:
        try:
            hints = typing.get_type_hints(function, include_extras=True)
        except Exception:
            continue
        for name, annotation in hints.items():
            setting = setting_of(annotation) if name != "return" else None
            if setting is None:
                continue
            existing = merged.setdefault(setting.key, setting)
            if existing != setting:
                raise ValueError(
                    f"The setting '{setting.key}' is declared twice, differently: "
                    f"{existing!r} and {setting!r}."
                )
    return sorted(merged.values(), key=lambda setting: setting.key)


def resolve_settings(
    variables: Mapping[str, Setting], bound_app: object, *, whose: str
) -> dict[str, str | None]:
    """Fill each parameter with its setting's value from the bound app.

    Raises:
        StateRequirementsNotMet: If the app holds no settings, or none for a required key.
    """
    from arkitekt_spec.declare.agents.errors import StateRequirementsNotMet

    if not variables:
        return {}
    if not isinstance(bound_app, SettingsSource):
        raise StateRequirementsNotMet(
            f"{whose} asks for a setting, but this agent is not bound to an app that has any."
        )
    values = bound_app.settings
    kwargs: dict[str, str | None] = {}
    for name, setting in variables.items():
        value = values.get(setting.key)
        if value is None and not setting.optional:
            raise StateRequirementsNotMet(
                f"{whose} needs the setting '{setting.key}', which this run does not have."
            )
        kwargs[name] = value
    return kwargs


def registry_settings(registry: "AppRegistry") -> list[Setting]:
    """What an assembled app's actions and hooks ask for."""
    hooks = registry.hooks_registry
    functions = [d.function for d in registry.declared_implementations.values()]
    for group in (hooks.startup_hooks, hooks.background_worker, hooks.shutdown_hooks):
        functions += [getattr(hook, "func", hook) for hook in group.values()]
    return settings_of(functions)


def apply_settings(
    declared: typing.Iterable[Setting], values: Mapping[str, str]
) -> tuple[dict[str, str | None], list[str]]:
    """Each declared setting's value (its default when unset), and the required keys left without one."""
    declared = list(declared)
    resolved = {s.key: values.get(s.key, s.default) for s in declared}
    missing = [s.key for s in declared if resolved[s.key] is None and not s.optional]
    return resolved, missing
