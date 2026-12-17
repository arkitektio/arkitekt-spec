"""An action that takes a ``Trajectory`` and one ``Thing`` carries it (RFC-2)."""

from typing import Annotated

import pytest

from arkitekt_spec.declare.app import AppRegistry
from arkitekt_spec.declare.routes import Route, Trajectory
from arkitekt_spec.declare.things import Thing, thing


@thing(label="plate")
class Plate(Thing):
    """A plate."""


class Arm:
    def carry(self, thing: Plate, route: Trajectory) -> None:
        """Carry."""
        ...


def test_the_thing_it_carries_is_an_argument_on_both_sides() -> None:
    robot, caller = AppRegistry(), AppRegistry()

    def carry(thing: Plate, route: Trajectory) -> None:
        """Carry."""

    robot.register_action(carry)
    robot.validate()
    implementation = robot.implementations["carry"]
    assert not implementation.dependencies
    plate, route = implementation.definition.args
    assert (plate.kind, plate.identifier) == ("STRUCTURE", "@rekuest/thing")
    assert [(r.key, r.value) for r in plate.requires or ()] == [
        ("@rekuest/label", "plate")
    ]
    assert (route.kind, route.identifier) == ("MODEL", "@rekuest/trajectory")

    # The workflow's app declared Plate, which there is a dependency everywhere else.
    caller.declare(app="rekuest.thing")(Plate)
    caller.declare(app="lab")(Arm)

    def load(
        plate: Plate,
        arm: Arm,
        to_stage: Annotated[Trajectory, Route("arm", "arm.a", "arm.b")],
    ) -> None:
        """Load."""

    caller.register_workflow(load)
    workflow = caller.implementations["load"]
    assert not workflow.definition.args
    arm = next(d for d in workflow.dependencies or () if d.key == "arm")
    (demanded,) = arm.action_dependencies or ()
    assert demanded.definition is not None
    assert demanded.definition.args == implementation.definition.args


def test_two_things_are_refused() -> None:
    def swap(a: Plate, b: Plate, route: Trajectory) -> None:
        """Swap."""

    with pytest.raises(ValueError, match="which one moves"):
        AppRegistry().register_action(swap)


def test_a_route_without_a_thing_stays_a_dict() -> None:
    registry = AppRegistry()

    def move(route: Trajectory) -> None:
        """Move."""

    registry.register_action(move)
    (port,) = registry.implementations["move"].definition.args
    assert port.kind == "DICT"
