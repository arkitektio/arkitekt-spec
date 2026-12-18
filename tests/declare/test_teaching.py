"""A teaching action (RFC-2): its ``Teaching`` parameter names the two slots, it returns
``Taught``, and the state its agent needs to carry along the route travels with it."""

from typing import Annotated

import pytest

from arkitekt_spec.actions import DescriptorOperator
from arkitekt_spec.declare.app import AppRegistry
from arkitekt_spec.declare.routes import Taught, Teaching
from arkitekt_spec.declare.task import StateRequirement

GRIPPER = StateRequirement(
    state="arm", path="/tool", operator=DescriptorOperator.EQUALS, value="gripper"
)


def test_a_teaching_action_says_what_it_teaches() -> None:
    registry = AppRegistry()

    def teach(route: Annotated[Teaching, GRIPPER]) -> Taught:
        """Teach."""
        return Taught("t")

    registry.register_action(teach)
    implementation = registry.implementations["teach"]
    assert implementation.teaches is not None
    assert implementation.teaches.port == "route"
    assert [r.path for r in implementation.teaches.requires] == ["/tool"]
    assert [p.kind for p in implementation.definition.args] == ["DICT"]
    assert [r.key for r in implementation.definition.returns] == ["handle", "points"]


def test_an_action_without_teaching_keeps_its_wire_bytes() -> None:
    registry = AppRegistry()

    def plain(x: int) -> int:
        """Plain."""
        return x

    registry.register_action(plain)
    dumped = registry.implementations["plain"].model_dump(exclude_none=True)
    assert "teaches" not in dumped


@pytest.mark.parametrize("which", ["two routes", "no Taught"])
def test_a_teaching_action_is_refused_unless_it_teaches_one_route(which: str) -> None:
    registry = AppRegistry()

    def two(a: Teaching, b: Teaching) -> Taught:
        """Two."""
        return Taught("t")

    def untaught(a: Teaching) -> str:
        """Untaught."""
        return "t"

    with pytest.raises(ValueError, match="one route|returns Taught"):
        if which == "two routes":
            registry.register_action(two)
        else:
            registry.register_action(untaught)
