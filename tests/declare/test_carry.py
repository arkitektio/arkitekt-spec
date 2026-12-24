"""What an action that moves things declares, and the locks a workflow may take (RFC-2)."""

from typing import Annotated

import pytest

from arkitekt_spec.declare.app import AppRegistry
from arkitekt_spec.declare.locks import Lock
from arkitekt_spec.declare.routes import MultiRoute, Route, Trajectory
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
    assert arm.action_dependencies is not None
    (demanded,) = arm.action_dependencies
    assert demanded.definition is not None
    assert demanded.definition.args == implementation.definition.args


def test_a_swap_takes_two_things() -> None:
    registry = AppRegistry()

    def swap(a: Plate, b: Plate, there: Trajectory, back: Trajectory) -> None:
        """Swap."""

    registry.register_action(swap)
    ports = registry.implementations["swap"].definition.args
    assert [port.identifier for port in ports] == [
        *["@rekuest/thing"] * 2,
        *["@rekuest/trajectory"] * 2,
    ]


def test_a_protocol_demands_locks() -> None:
    class Scope:
        motion: Lock

        def park(self) -> None:
            """Park."""
            ...

    registry = AppRegistry()
    registry.declare(app="scope")(Scope)

    def image(scope: Scope) -> None:
        """Image."""

    registry.register_workflow(image)
    dependencies = registry.implementations["image"].dependencies
    assert dependencies is not None
    (scope,) = dependencies
    assert scope.locks == ("motion",)


def test_moving_without_a_runtime_is_only_the_block() -> None:
    with Trajectory(handle="a").moving(object()) as route:
        assert route.handle == "a"


def test_moving_is_the_robots_own() -> None:
    thing, route = object(), Trajectory(handle="a")
    with route.taking(thing, into="gripper"):
        pass
    with route.putting(thing):
        pass
    planned = Trajectory(route=Route("arm", "a.a", "b.b"))
    with pytest.raises(TypeError, match="in its own action"):
        planned.taking(thing, into="gripper")
    with pytest.raises(TypeError, match="in its own action"), planned.moving(thing):
        pass


def test_a_route_without_a_thing_stays_a_dict() -> None:
    registry = AppRegistry()

    def move(route: Trajectory) -> None:
        """Move."""

    registry.register_action(move)
    (port,) = registry.implementations["move"].definition.args
    assert port.kind == "DICT"


def test_a_person_picks_who_a_route_names() -> None:
    registry = AppRegistry()
    registry.declare(app="rekuest.thing")(Plate)
    registry.declare(app="lab", auto_resolvable=True)(Arm)

    def load(
        plate: Plate,
        arm: Arm,
        to_rack: Annotated[MultiRoute, Route("arm", "arm.in", "arm.rack[*]")],
    ) -> None:
        """Load."""

    with pytest.raises(ValueError, match="'arm' has slots or is part of a route"):
        registry.register_workflow(load)


def test_a_family_of_routes_leaves_its_place_to_the_server() -> None:
    to_rack = MultiRoute(Route("arm", "scope.stage", "bench.rack[*]"))
    assert to_rack.free().route == to_rack.route
    assert to_rack[3].route == Route("arm", "scope.stage", "bench.rack[3]")
    with pytest.raises(TypeError, match="is one place"):
        to_rack.of("holder")
