"""A setting asked for by annotation is injected, never a port, and declared by the app."""

from typing import Annotated

from arkitekt_spec import Setting
from arkitekt_spec.declare.definition.define import prepare_definition
from arkitekt_spec.declare.settings import settings_of
from arkitekt_spec.declare.structures.registry import StructureRegistry

KEY = Setting(key="openai_api_key", kind="openai", secret=True)


def summarize(text: str, key: Annotated[str, KEY]) -> str:
    return text


def test_a_setting_is_declared_and_is_no_port() -> None:
    definition = prepare_definition(summarize, StructureRegistry())
    assert [arg.key for arg in definition.args] == ["text"]
    assert settings_of([summarize]) == [KEY]
