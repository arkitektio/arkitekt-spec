"""The action language: how an app describes its actions, states, locks and bloks.

Owned by the spec. This module was seeded on 2026-09-28 from rekuest's generated
protocol inputs (``rekuest/protocol/schema.py``), with the rekuest-specific traits
left out, and is hand-maintained from then on -- it is NOT regenerated. rekuest
(``rekuest.protocol``), the kabinet client and the servers take these types from here.

Unlike the envelope models, these refuse unknown keys (``extra='forbid'``): a typo in
a port must fail where it is written. Consumers therefore upgrade the spec before
producers start emitting a new field.
"""

import hashlib
import json
from enum import Enum
from typing import Annotated, Any, Literal, Self

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

from arkitekt_spec.rules import (
    ActionBlokRules,
    AgentRules,
    AskBlokRules,
    BlokRules,
    DefinitionRules,
    EffectRules,
    FitsRules,
    ImplementationRules,
    InformBlokRules,
    PortRules,
    SliderRules,
    StateChoiceRules,
    ValidatorRules,
    check_widget_tree,
)
from arkitekt_spec.scalars import (
    JSONSerializable,
    SearchQuery,
)


class GraphQLDefault:
    """Records a GraphQL field schema default value. The client omits the field so the server applies its own default; this preserves the value for introspection."""

    def __init__(self, value: str) -> None:
        """Record the default, as the schema spells it."""
        self.value = value

    def __repr__(self) -> str:
        """Show the recorded default."""
        return "GraphQLDefault(" + repr(self.value) + ")"


class ActionModel(BaseModel):
    """The base of every action-language model: an explicit null means "the default".

    GraphQL clients omit a field to get its server-side default, and older producers
    wrote that omission as an explicit ``null`` (e.g. ``pure: null``). The defaults
    live on the models here, so a ``null`` for a field whose default is not ``None``
    is dropped before validation and the default applies -- the same value the server
    would have filled in, which is also what keeps :func:`definition_hash` identical
    on both sides.
    """

    @model_validator(mode="before")
    @classmethod
    def _null_means_default(cls, data: Any) -> Any:  # noqa: ANN401
        if not isinstance(data, dict):
            return data
        dropped: dict[str, Any] = {}
        items: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
        for key, value in items.items():
            if value is None:
                field = cls.model_fields.get(key) or next(
                    (
                        f
                        for f in cls.model_fields.values()
                        if f.validation_alias is not None
                        and key in getattr(f.validation_alias, "choices", ())
                    ),
                    None,
                )
                if (
                    field is not None
                    and not field.is_required()
                    and field.get_default(call_default_factory=True) is not None
                ):
                    continue
            dropped[key] = value
        return dropped


class ActionKind(str, Enum):
    """The kind of action."""

    FUNCTION = "FUNCTION"
    GENERATOR = "GENERATOR"
    __str__ = str.__str__


class DescriptorOperator(str, Enum):
    """The operator of a requires/provides descriptor: how a port's constraint compares the object's value at `key` with `value`."""

    MATCHES = "MATCHES"
    EXISTS = "EXISTS"
    LTE = "LTE"
    GTE = "GTE"
    EQUALS = "EQUALS"
    CONTAINS = "CONTAINS"
    NOT_EQUALS = "NOT_EQUALS"
    IN = "IN"
    NOT_IN = "NOT_IN"
    __str__ = str.__str__


class Effects(str, Enum):
    """What running an implementation again would do to the world. Purely informational: it is shown to whoever decides about a lost task (an ``AgentLost``, a hold), and never drives what the server does."""

    NONE = "NONE"
    REPEATABLE = "REPEATABLE"
    UNKNOWN = "UNKNOWN"
    IRREVERSIBLE = "IRREVERSIBLE"
    __str__ = str.__str__


class Execution(str, Enum):
    """How an implementation runs. A WORKFLOW may call other actions and is resumed from its journal when its agent dies; a PLAIN implementation may not call other actions, and a task of it whose agent dies ends LOST."""

    PLAIN = "PLAIN"
    WORKFLOW = "WORKFLOW"
    __str__ = str.__str__


class EffectKind(str, Enum):
    """The kind of effect."""

    MESSAGE = "MESSAGE"
    HIDE = "HIDE"
    CUSTOM = "CUSTOM"
    __str__ = str.__str__


class OptionKey(str, Enum):
    """No documentation"""

    LABEL = "LABEL"
    DESCRIPTION = "DESCRIPTION"
    LOGO = "LOGO"
    VALUE = "VALUE"
    __str__ = str.__str__


class ComponentContext(str, Enum):
    """What draws a blok, as its ``<Blok context=...>`` says. A blok's tree starts in PANEL."""

    PANEL = "PANEL"
    "Panels, dashboards and popouts: a flat rectangle the host lays out."
    SCENE = "SCENE"
    "A 3D view."
    LOGO = "LOGO"
    "An SVG drawing: an agent's logo (kind agent), drawn against its demo state, or an action's (kind action), drawn against the task the viewer last ran of it."


class PortKind(str, Enum):
    """The kind of a port: its structural type. Decides which of children, identifier and choices the port must, may or must not carry (see docs/design/ports.md)."""

    INT = "INT"
    "An integer. No children; choices optional."
    STRING = "STRING"
    "A string. No children; choices optional."
    STRUCTURE = "STRUCTURE"
    "A reference to an object held by a service, typed by `identifier` (@package/key, required). Values are ids. No children."
    LIST = "LIST"
    "A list; exactly one child describes the item type (conventionally keyed '...')."
    BOOL = "BOOL"
    "A boolean. No children."
    DICT = "DICT"
    "A string-keyed map. One child keyed '...' describes a homogeneous value type; several named children describe the known keys."
    FLOAT = "FLOAT"
    "A floating point number. No children; choices optional."
    DATE = "DATE"
    "An ISO-8601 date or datetime string. No children."
    UNION = "UNION"
    "One of several variants; at least two children, each a variant."
    ENUM = "ENUM"
    "One of a fixed set of values; `choices` required."
    MODEL = "MODEL"
    "An object with named fields; at least one child per field, `identifier` optional."
    MEMORY_STRUCTURE = "MEMORY_STRUCTURE"
    "A reference to an object that lives in the agent's memory, typed by `identifier` (required). Makes the action LOCAL-scoped. No children."
    INTERFACE = "INTERFACE"
    "A reference to any object implementing an interface, typed by `identifier` (required). No children."
    QUANTITY = "QUANTITY"
    "A physical quantity with a unit; `reference_unit` required, `dimension` derived. No children."
    CALLBACK = "CALLBACK"
    "A catalog prop that holds a call (onClick); its children are the payload it is called with. Never an agent's port."
    ASSET = "ASSET"
    "A catalog prop that names a file an app registered (`self.assets.<name>`). No children. Never an agent's port."
    BINDING = "BINDING"
    "A catalog prop that reads and writes a local (`bind`); its one child, keyed '...', is what it writes. Never an agent's port."
    __str__ = str.__str__


CATALOG_ONLY_KINDS = frozenset({"CALLBACK", "ASSET", "BINDING"})
"""Kinds a catalog types a prop by and no agent declares (an action's, a state's, a local's port)."""


def reject_catalog_only_kind(kind: object) -> None:
    """Refuse a kind only a catalog types by, on a port an agent declares.

    Raises:
        ValueError: If ``kind`` is CALLBACK, ASSET or BINDING.
    """
    name = getattr(kind, "value", kind)
    if name in CATALOG_ONLY_KINDS:
        raise ValueError(
            f"a {name} port: CALLBACK, ASSET and BINDING type a catalog's props, never an action's, a state's or a local's (port.catalog_only)"
        )


class ChoiceAssignWidgetInput(ActionModel):
    """A dropdown over the port's `choices`."""

    kind: Literal["CHOICE"] = Field(default="CHOICE")
    follow_value: str | None = Field(
        validation_alias=AliasChoices("follow_value", "followValue"),
        serialization_alias="followValue",
        default=None,
        description="Port path of another port whose value this widget follows and mirrors.",
    )
    placeholder: str | None = Field(
        default=None,
        description="The placeholder text shown before a choice is made. The choices themselves are the port's `choices`.",
    )

    def model_post_init(self, context: Any, /) -> None:  # noqa: ANN401, D102
        self.__pydantic_fields_set__.update({"kind"})

    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ChoiceReturnWidgetInput(ActionModel):
    """Displays the port's `choices` label for a returned value."""

    kind: Literal["CHOICE"] = Field(default="CHOICE")

    def model_post_init(self, context: Any, /) -> None:  # noqa: ANN401, D102
        self.__pydantic_fields_set__.update({"kind"})

    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class CustomAssignWidgetInput(ActionModel):
    """A catalog component rendered as the port's widget."""

    kind: Literal["CUSTOM"] = Field(default="CUSTOM")
    follow_value: str | None = Field(
        validation_alias=AliasChoices("follow_value", "followValue"),
        serialization_alias="followValue",
        default=None,
        description="Port path of another port whose value this widget follows and mirrors.",
    )
    component: str = Field(
        description="The catalog component to render. The port value is in scope as the reserved root `value`."
    )
    props: tuple["ComponentPropInput", ...] | None = Field(
        default=None,
        description="Props of the component. value_paths may only reference `value` and `dependencies`; agent calls are not allowed.",
    )
    children: tuple["ComponentNodeInput", ...] | None = Field(
        default=None,
        exclude_if=lambda children: not children,
        description="The component's children: a tree of blok nodes under the same rules as its props. Left out of the definition's hash when empty, so a widget without any keeps the hash it has.",
    )
    dependencies: Annotated[tuple[str, ...], GraphQLDefault("[]")] = Field(
        default=(),
        description="The other ports (port paths, `..` traverses children) whose values the props may reference.",
    )
    "The other ports (port paths, `..` traverses children) whose values the props may reference.\nDefault: []"
    fallback: "AssignWidgetInput | None" = Field(
        default=None,
        description="Widget to render when the UI has no such component in its catalog.",
    )

    def model_post_init(self, context: Any, /) -> None:  # noqa: ANN401, D102
        self.__pydantic_fields_set__.update({"kind"})

    @model_validator(mode="after")
    def _tree_is_pure(self) -> Self:
        declared = [
            prop.declares_value for prop in self.props or () if prop.declares_value
        ]
        check_widget_tree(
            self.children, [*self.dependencies, *declared], "CustomAssignWidget"
        )
        return self

    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class BlokAssignWidgetInput(ActionModel):
    """A port blok as the port's widget: BSX the form draws where the port's control would be."""

    kind: Literal["BLOK"] = Field(default="BLOK")
    follow_value: str | None = Field(
        validation_alias=AliasChoices("follow_value", "followValue"),
        serialization_alias="followValue",
        default=None,
        description="Port path of another port whose value this widget follows and mirrors.",
    )
    source: str = Field(
        min_length=1,
        description='The port blok as v2 BSX: one `<Blok kind="port" context="panel">`. It reads the port as `port`, the form\'s other arguments as `args` and the agents a run would get as `self` and `deps`; it writes `port.value` and calls no agent.',
    )
    vocab: Literal[2] = Field(
        default=2,
        description="The blok language version the source speaks; 2 is the only one.",
    )
    fallback: "AssignWidgetInput | None" = Field(
        default=None,
        description="Widget to render where the UI draws no port bloks; the port's own kind's widget when left out.",
    )

    def model_post_init(self, context: Any, /) -> None:  # noqa: ANN401, D102
        self.__pydantic_fields_set__.update({"kind", "vocab"})

    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class CustomReturnWidgetInput(ActionModel):
    """A catalog component rendered for a returned value."""

    kind: Literal["CUSTOM"] = Field(default="CUSTOM")
    component: str = Field(
        description="The catalog component to render. The returned value is in scope as the reserved root `value`."
    )
    props: tuple["ComponentPropInput", ...] | None = Field(
        default=None,
        description="Props of the component; value_paths may only reference `value`, agent calls are not allowed.",
    )

    def model_post_init(self, context: Any, /) -> None:  # noqa: ANN401, D102
        self.__pydantic_fields_set__.update({"kind"})

    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ProxyAssignWidgetInput(ActionModel):
    """Delegates the port to a port of another action."""

    kind: Literal["PROXY"] = Field(default="PROXY")
    follow_value: str | None = Field(
        validation_alias=AliasChoices("follow_value", "followValue"),
        serialization_alias="followValue",
        default=None,
        description="Port path of another port whose value this widget follows and mirrors.",
    )
    target_port: str = Field(
        validation_alias=AliasChoices("target_port", "targetPort"),
        serialization_alias="targetPort",
        description="The port key on the targeted action.",
    )
    target_action: str = Field(
        validation_alias=AliasChoices("target_action", "targetAction"),
        serialization_alias="targetAction",
        description="The action to target: an action-dependency key of `target_dependency` when that is set.",
    )
    target_dependency: str | None = Field(
        validation_alias=AliasChoices("target_dependency", "targetDependency"),
        serialization_alias="targetDependency",
        default=None,
        description="The agent dependency (by key) that provides the targeted action; omitted: the implementing agent itself.",
    )

    def model_post_init(self, context: Any, /) -> None:  # noqa: ANN401, D102
        self.__pydantic_fields_set__.update({"kind"})

    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class SearchAssignWidgetInput(ActionModel):
    """A search over a ward for STRUCTURE ports (or lists of them)."""

    kind: Literal["SEARCH"] = Field(default="SEARCH")
    follow_value: str | None = Field(
        validation_alias=AliasChoices("follow_value", "followValue"),
        serialization_alias="followValue",
        default=None,
        description="Port path of another port whose value this widget follows and mirrors.",
    )
    query: SearchQuery = Field(
        description="The GraphQL query the ward executes to populate the choices. Must be a single `query` operation declaring `$search: String` and `$values: [ID!]`, plus one variable per filter port key."
    )
    ward: str = Field(description="The ward (service) that executes the query.")
    filters: tuple["ArgPortInput", ...] | None = Field(
        default=None,
        description="Filter ports whose values are passed to the query as variables named by their keys.",
    )
    dependencies: Annotated[tuple[str, ...], GraphQLDefault("[]")] = Field(
        default=(),
        description="The other ports (port paths, `..` traverses children) whose values the query may reference.",
    )
    "The other ports (port paths, `..` traverses children) whose values the query may reference.\nDefault: []"
    placeholder: str | None = Field(default=None, description="The placeholder text.")

    def model_post_init(self, context: Any, /) -> None:  # noqa: ANN401, D102
        self.__pydantic_fields_set__.update({"kind"})

    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class SliderAssignWidgetInput(SliderRules, ActionModel):
    """A numeric slider for INT, FLOAT and QUANTITY ports."""

    kind: Literal["SLIDER"] = Field(default="SLIDER")
    follow_value: str | None = Field(
        validation_alias=AliasChoices("follow_value", "followValue"),
        serialization_alias="followValue",
        default=None,
        description="Port path of another port whose value this widget follows and mirrors.",
    )
    min: float | None = Field(default=None, description="The minimum value.")
    max: float | None = Field(default=None, description="The maximum value.")
    step: float | None = Field(
        default=None,
        description="The step between selectable values; must be positive.",
    )

    def model_post_init(self, context: Any, /) -> None:  # noqa: ANN401, D102
        self.__pydantic_fields_set__.update({"kind"})

    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class StateChoiceAssignWidgetInput(StateChoiceRules, ActionModel):
    """A choice over entries of an agent's state."""

    kind: Literal["STATE_CHOICE"] = Field(default="STATE_CHOICE")
    follow_value: str | None = Field(
        validation_alias=AliasChoices("follow_value", "followValue"),
        serialization_alias="followValue",
        default=None,
        description="Port path of another port whose value this widget follows and mirrors.",
    )
    dependency: str | None = Field(
        default=None,
        description="The agent dependency (by key) whose state provides the choices; omitted: the implementing agent's own state.",
    )
    state_path: str | None = Field(
        validation_alias=AliasChoices("state_path", "statePath"),
        serialization_alias="statePath",
        default=None,
        description="Static JSON pointer into the state value that provides the choices. Mutually exclusive with `state_call`.",
    )
    state_call: "UtilCallInput | None" = Field(
        validation_alias=AliasChoices("state_call", "stateCall"),
        serialization_alias="stateCall",
        default=None,
        description="Pure UtilCall returning that pointer dynamically; may reference `state`, `value` and `dependencies`. Mutually exclusive with `state_path`.",
    )
    state_accessors: tuple["StateAccessorInput", ...] | None = Field(
        validation_alias=AliasChoices("state_accessors", "stateAccessors"),
        serialization_alias="stateAccessors",
        default=None,
        description="How to read label/description/logo/value out of each state entry; each accessor is a static pointer or a pure call.",
    )
    dependencies: Annotated[tuple[str, ...], GraphQLDefault("[]")] = Field(
        default=(),
        description="The other ports (port paths, `..` traverses children) whose values the calls may reference.",
    )
    "The other ports (port paths, `..` traverses children) whose values the calls may reference.\nDefault: []"

    def model_post_init(self, context: Any, /) -> None:  # noqa: ANN401, D102
        self.__pydantic_fields_set__.update({"kind"})

    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class StringAssignWidgetInput(ActionModel):
    """A text input for STRING ports."""

    kind: Literal["STRING"] = Field(default="STRING")
    follow_value: str | None = Field(
        validation_alias=AliasChoices("follow_value", "followValue"),
        serialization_alias="followValue",
        default=None,
        description="Port path of another port whose value this widget follows and mirrors.",
    )
    placeholder: str | None = Field(default=None, description="The placeholder text.")
    as_paragraph: bool | None = Field(
        validation_alias=AliasChoices("as_paragraph", "asParagraph"),
        serialization_alias="asParagraph",
        default=None,
        description="Render as a multi-line paragraph.",
    )

    def model_post_init(self, context: Any, /) -> None:  # noqa: ANN401, D102
        self.__pydantic_fields_set__.update({"kind"})

    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ActionArgumentInput(ActionModel):
    """A JSON-serializable argument entry for a multi-agent action trigger."""

    key: str | None = Field(default=None, description="The argument property name.")
    value_literal: JSONSerializable | None = Field(
        validation_alias=AliasChoices("value_literal", "valueLiteral"),
        serialization_alias="valueLiteral",
        default=None,
        description="Static literal value if not dynamically bound.",
    )
    value_path: str | None = Field(
        validation_alias=AliasChoices("value_path", "valuePath"),
        serialization_alias="valuePath",
        default=None,
        description="JSON Pointer referencing the shared Blok state to inject into this argument slot dynamically.",
    )
    agent_call: "AgentProbeInput | None" = Field(
        validation_alias=AliasChoices("agent_call", "agentCall"),
        serialization_alias="agentCall",
        default=None,
        description="Defines a nested agent call if this argument should trigger an agent interaction.",
    )
    util_call: "UtilCallInput | None" = Field(
        validation_alias=AliasChoices("util_call", "utilCall"),
        serialization_alias="utilCall",
        default=None,
        description="Defines a nested utility call if this argument should trigger a system utility interaction.",
    )
    value_list: tuple["ActionArgumentInput", ...] | None = Field(
        validation_alias=AliasChoices("value_list", "valueList"),
        serialization_alias="valueList",
        default=None,
        description="Defines a list of values if this argument should be an array.",
    )
    value_dict: tuple["ActionArgumentInput", ...] | None = Field(
        validation_alias=AliasChoices("value_dict", "valueDict"),
        serialization_alias="valueDict",
        default=None,
        description="Defines a list of key-value pairs if this argument should be a dictionary.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ActionDemandInput(ActionModel):
    """Pure matching criteria for an action: hash or name short-circuits, arg/return
    port matches, protocols and forced port counts. Used directly by query filters and, wrapped
    in an ActionDependencyInput, by dependency declarations."""

    hash: str | None = Field(
        default=None,
        description="The exact hash of the action. When set, matching short-circuits on the hash and everything else is ignored.",
    )
    key: str | None = Field(
        default=None,
        description="The action's key within its app, e.g. 'open_image'. Together with `app` this is the preferred identification of the demanded action.",
    )
    app: str | None = Field(
        default=None,
        description="The identifier of the app providing the action, e.g. 'imagej'. Omit (or drop when loosening) to allow equivalent actions from any app.",
    )
    version: str | None = Field(
        default=None, description="The exact version of the action."
    )
    name: str | None = Field(
        default=None, description="The display name of the action to match."
    )
    arg_matches: tuple["PortMatchInput", ...] | None = Field(
        validation_alias=AliasChoices("arg_matches", "argMatches"),
        serialization_alias="argMatches",
        default=None,
        description="The matches the action's arg ports must satisfy.",
    )
    return_matches: tuple["PortMatchInput", ...] | None = Field(
        validation_alias=AliasChoices("return_matches", "returnMatches"),
        serialization_alias="returnMatches",
        default=None,
        description="The matches the action's return ports must satisfy.",
    )
    protocols: tuple[str, ...] | None = Field(
        default=None,
        description="Protocols (by name) the action must implement, e.g. 'predicate'.",
    )
    force_arg_length: int | None = Field(
        validation_alias=AliasChoices("force_arg_length", "forceArgLength"),
        serialization_alias="forceArgLength",
        default=None,
        description="Require that the action has exactly this number of root args.",
    )
    force_return_length: int | None = Field(
        validation_alias=AliasChoices("force_return_length", "forceReturnLength"),
        serialization_alias="forceReturnLength",
        default=None,
        description="Require that the action has exactly this number of root returns.",
    )
    pure: bool | None = Field(
        default=None,
        description="Require the action to be (or not be) pure. Omit to match either.",
    )
    idempotent: bool | None = Field(
        default=None,
        description="Require the action to be (or not be) idempotent. Omit to match either.",
    )
    stateful: bool | None = Field(
        default=None,
        description="Require the action to be (or not be) stateful. Omit to match either.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ActionDependencyInput(ActionModel):
    """A named action requirement of a dependency: a slot key plus the demand the
    resolved action must satisfy, and resolution-lifecycle filters."""

    key: str = Field(
        description="The local slot key of this action requirement — callers reference it when assigning."
    )
    description: str | None = Field(
        default=None,
        description="The description of the dependency, why it is needed and what it is used for.",
    )
    demand: ActionDemandInput | None = Field(
        default=None,
        description="The matching criteria the resolved action must satisfy (app/key preferred; matches loosen).",
    )
    optional: Annotated[bool, GraphQLDefault("False")] = Field(
        default=False,
        description="Whether the dependency is optional or not. If the dependency is optional, the agent doesn't have to provide it to be potentially callable",
    )
    "Whether the dependency is optional or not. If the dependency is optional, the agent doesn't have to provide it to be potentially callable\nDefault: False"
    allow_inactive: Annotated[bool, GraphQLDefault("True")] = Field(
        validation_alias=AliasChoices("allow_inactive", "allowInactive"),
        serialization_alias="allowInactive",
        default=True,
        description="Allow inactive nodes, defaults to true",
    )
    "Allow inactive nodes, defaults to true\nDefault: True"
    definition: "DefinitionInput | None" = Field(
        default=None,
        description='The demanded action in full, so a person can take it on ("Do it myself").',
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ThingSourceDesignInput(ActionModel):
    """Where to order one. What to make one from is its reference blok's `Printable` parts."""

    vendor: str | None = Field(default=None, description="Who sells it.")
    part: str | None = Field(default=None, description="The vendor's part number.")
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ThingDesignInput(ActionModel):
    """A depended-on thing's design: what must hold of it. Its slots are demanded of the bound
    thing; the rest is shown."""

    label: str | None = Field(default=None, description="Filters pickers ('holder').")
    reference: str | None = Field(
        default=None,
        description="One way to make it: a scene blok of the declaring app, by name. Shown, never matched.",
    )
    source: ThingSourceDesignInput | None = Field(
        default=None, description="How to get one."
    )
    footprint: tuple[float, float, float] | None = Field(
        default=None,
        description="[x, y, z] in meters: the box it takes, its origin the base centre.",
    )
    slots: "tuple[AgentSlotInput, ...] | None" = Field(
        default=None,
        description="Its slots, posed in its frame: made with it when made from this design.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class SlotDemandInput(ActionModel):
    """A slot the agent bound to a dependency must have."""

    name: str = Field(
        min_length=1, description="'sample'; a family's 'rack' matches 'rack[0]', …"
    )
    extent: tuple[float, float, float] | None = Field(
        default=None, description="Takes something this big: [x, y, z] in meters."
    )
    family: bool = Field(default=False, description="A family of slots (`Slots`).")
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class RouteDeclarationInput(ActionModel):
    """A route an implementation moves things along, over its dependency keys. Bound when used."""

    key: str = Field(description="The route parameter.")
    mover: str = Field(description="The dependency that carries.")
    source: str = Field(description="'<dependency>.<slot>'.")
    target: str = Field(description="The same; a family member as 'rack[*]'.")
    multi: bool = Field(default=False, description="A family of routes (`MultiRoute`).")
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class RouteStateRequirementInput(ActionModel):
    """What an agent's own state must hold: a mover's to carry along a route it was taught, a
    slot's owner's for a route to end there."""

    state: str = Field(description="The state's interface on the agent.")
    path: str = Field(description="An RFC 6901 pointer into the state's value.")
    operator: DescriptorOperator = Field(
        description="How the value at `path` compares."
    )
    value: Any | None = Field(default=None, description="What it is compared with.")
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class TeachingInput(ActionModel):
    """An implementation that teaches its agent a route: recorded when its task completes."""

    port: str = Field(description="The `Teaching` parameter: the two slots.")
    requires: tuple[RouteStateRequirementInput, ...] = Field(
        default=(),
        description="What its state must hold to carry along what it was taught.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class AgentDependencyInput(ActionModel):
    """A dependency for a implementation. By defining dependencies, you can
    create a dependency graph for your implementations and actions"""

    key: str = Field(
        description="The key of this dependency, when assigning you can reference this key to specify which agent_dependency you are assigning to."
    )
    app: str | None = Field(
        default=None,
        description="Which app this dependency corresponds to (i.e. do you want to use a stardist agent for that or imagej agents needs to be a world unique classsifier (reverse domain notation) that identifies the type of agent you want to use, and then we can have multiple agents of the same type running in the system, e.g. startdist could be the app for all agents that correpsond to a startdist instance)",
    )
    version: str | None = Field(
        default=None,
        description="The version of the app this dependency corresponds to.",
    )
    name: str | None = Field(
        default=None,
        description="The name of the agent. This is used to identify the agent in the system.",
    )
    description: str | None = Field(
        default=None,
        description="A description of the dependency, why it is needed and what it is used for. This can be used to provide more context to users when assigning dependencies.",
    )
    optional: Annotated[bool, GraphQLDefault("False")] = Field(
        default=False,
        description="Whether the dependency is optional or not. If the dependency is optional, users can choose to not provide it",
    )
    "Whether the dependency is optional or not. If the dependency is optional, users can choose to not provide it\nDefault: False"
    action_dependencies: tuple[ActionDependencyInput, ...] | None = Field(
        validation_alias=AliasChoices("action_dependencies", "actionDependencies"),
        serialization_alias="actionDependencies",
        default=None,
        description="The named action requirements of the agent — each a slot key plus the demand the resolved action must satisfy.",
    )
    state_dependencies: tuple["StateDependencyInput", ...] | None = Field(
        validation_alias=AliasChoices("state_dependencies", "stateDependencies"),
        serialization_alias="stateDependencies",
        default=None,
        description="The named state requirements of the agent — each a slot key plus the demand the agent's state must satisfy.",
    )
    auto_resolvable: Annotated[bool, GraphQLDefault("False")] = Field(
        validation_alias=AliasChoices("auto_resolvable", "autoResolvable"),
        serialization_alias="autoResolvable",
        default=False,
        description="Whether this dependency is auto resolvable or not. If so we will try to automatically resolve it based on the demands specified in the dependency and the capabilities of the available agents in the system. This is used to identify the demand in the system. Attention if any of the dependencies of this agent dependency is not auto resolvable, this dependency will also not be auto resolvable",
    )
    "Whether this dependency is auto resolvable or not. If so we will try to automatically resolve it based on the demands specified in the dependency and the capabilities of the available agents in the system. This is used to identify the demand in the system. Attention if any of the dependencies of this agent dependency is not auto resolvable, this dependency will also not be auto resolvable\nDefault: False"
    mutually_exclusive_keys: tuple[str, ...] | None = Field(
        validation_alias=AliasChoices(
            "mutually_exclusive_keys", "mutuallyExclusiveKeys"
        ),
        serialization_alias="mutuallyExclusiveKeys",
        default=None,
        description="A list of keys of other agent dependencies that are mutually exclusive with this one. This means two agent dependencies with mutually exclusive keys cannot be assigned to the same implementing agent. This is used to identify the demand in the system.",
    )
    min_viable_instances: int | None = Field(
        validation_alias=AliasChoices("min_viable_instances", "minViableInstances"),
        serialization_alias="minViableInstances",
        default=None,
        description="The minimum amount of viable instances for the agent. This is used to identify the demand in the system.",
    )
    max_viable_instances: int | None = Field(
        validation_alias=AliasChoices("max_viable_instances", "maxViableInstances"),
        serialization_alias="maxViableInstances",
        default=None,
        description="The maximum amount of viable instances for the agent. This is used to identify the demand in the system.",
    )
    prefered_instances: int | None = Field(
        validation_alias=AliasChoices("prefered_instances", "preferedInstances"),
        serialization_alias="preferedInstances",
        default=None,
        description="The prefered amount of instances for the agent. This is used to identify the demand in the system.",
    )
    manual: bool | None = Field(
        default=None,
        description="False: never done by a person. Unset allows it.",
    )
    thing: ThingDesignInput | None = Field(
        default=None,
        description="A thing (kind THING) is depended on: its design. Left unset otherwise.",
    )
    slots: tuple[SlotDemandInput, ...] | None = Field(
        default=None,
        description="Slots the bound agent must have (protocol `Slot`/`Slots` attributes).",
    )
    locks: tuple[str, ...] | None = Field(
        default=None,
        description="Locks of the bound agent a run may take (protocol `Lock` attributes), by key.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class AgentProbeInput(ActionModel):
    """Defines a callback that routes user interactions directly to an Arkitekt Agent via Rekuest."""

    dependency: str = Field(
        description="The abstract agent dependency key declared in the Blok manifest (e.g., 'stage_dep')."
    )
    operation: str = Field(
        description="The target function name registered on that specific agent's worker thread loop."
    )
    arguments: tuple[ActionArgumentInput, ...] | None = Field(
        default=None,
        description="Key-value arguments map compiled for the target agent call.",
    )
    given: str | None = Field(
        default=None,
        description="`with <key>`: the dependencies the blok declares under that key (`<dependencies key=... />`), whose agents the run gets. Only on a call to `self`.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ArgPortFields(PortRules, ActionModel):
    """What an arg port and a blok local share: every field of a port but its ``kind``.

    :class:`ArgPortInput` adds a :class:`PortKind`; :class:`BlokLocalInput` adds a
    :data:`LocalKind`, which also takes ``ANY``.
    """

    key: str = Field(
        description="The key of the port: unique among its siblings, free of '..', not 'value'. LIST/DICT item ports are conventionally keyed '...'."
    )
    label: str | None = Field(
        default=None,
        description="The label of the port. This is the text that is displayed in the UI",
    )
    description: str | None = Field(
        default=None,
        description="The description of the port. This is the text that is displayed in the UI when the user hovers over the port",
    )
    identifier: str | None = Field(
        default=None,
        description="The identifier of the port's type, of the form @package/key. Required for STRUCTURE, MEMORY_STRUCTURE and INTERFACE, where it is the only identity a value has; optional for MODEL and ENUM, where it names the class or enum the port was built from so that agents can map a value back to it.",
    )
    nullable: Annotated[bool, GraphQLDefault("False")] = Field(
        default=False,
        description="Whether the port is nullable or not. If the port is nullable, it can be set to null. If the port is not nullable, it cannot be set to null",
    )
    "Whether the port is nullable or not. If the port is nullable, it can be set to null. If the port is not nullable, it cannot be set to null\nDefault: False"
    effects: tuple["EffectInput", ...] | None = Field(
        default=None, description="The effects of the port"
    )
    choices: tuple["ChoiceInput", ...] | None = Field(
        default=None,
        description="The values the port accepts (required for ENUM; optional for INT, FLOAT, STRING). Rendered by CHOICE widgets.",
    )
    reference_unit: str | None = Field(
        validation_alias=AliasChoices("reference_unit", "referenceUnit"),
        serialization_alias="referenceUnit",
        default=None,
        description='For QUANTITY ports: the canonical/reference unit of the physical quantity, e.g. "volt" or "farad". It is the default selection and the key used to resolve the concrete quantity type; other units of the same dimension are still allowed.',
    )
    proposed_units: tuple[str, ...] | None = Field(
        validation_alias=AliasChoices("proposed_units", "proposedUnits"),
        serialization_alias="proposedUnits",
        default=None,
        description='For QUANTITY ports: units offered as a dropdown in the UI, e.g. ["pF", "nF", "uF"]. Proposals only — any unit of the same dimension remains valid input.',
    )
    dimension: str | None = Field(
        default=None,
        description='For QUANTITY ports: the pint dimensionality string, e.g. "[mass] * [length] ** 2 / [time] ** 3 / [current]". This is the wiring-compatibility key between quantity ports.',
    )
    children: tuple["ArgPortInput", ...] | None = Field(
        default=None,
        description="The child ports (used for list, dict, union and model ports).",
    )
    validators: tuple["ValidatorInput", ...] | None = Field(
        default=None, description="The validators for the port"
    )
    default: Any | None = Field(
        default=None,
        description="The default value for the port; must fit the port's kind.",
    )
    widget: "AssignWidgetInput | None" = Field(
        default=None,
        description="The assign widget to use for this port, discriminated by `kind`.",
    )
    requires: tuple["RequiresInput", ...] | None = Field(
        default=None,
        description="The descriptors for the port. Descriptors are key-value pairs that can be used to add additional metadata to a port. When using rekuest's action search, you can filter actions based on their port descriptors",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ArgPortInput(ArgPortFields):
    """A Port is a single input or output of an action, identified by its `key` and typed by its `kind`.

    STRUCTURE, MEMORY_STRUCTURE and INTERFACE ports carry an `identifier` of the form `@package/key`
    (e.g. `@mikro/image`); ports with the same identifier are compatible. LIST and DICT ports have one
    child (the item type), UNION ports two or more (the variants), MODEL ports one per field. ENUM ports
    declare `choices`. See docs/design/ports.md for the full table.
    """

    kind: PortKind = Field(
        description="The kind of the port. This is the type of the port. Can be either int, string, structure, list, bool, dict, float, date, union or model"
    )


AssignWidgetInput = Annotated[
    BlokAssignWidgetInput
    | ChoiceAssignWidgetInput
    | CustomAssignWidgetInput
    | ProxyAssignWidgetInput
    | SearchAssignWidgetInput
    | SliderAssignWidgetInput
    | StateChoiceAssignWidgetInput
    | StringAssignWidgetInput,
    Field(discriminator="kind"),
]


LOCAL_ANY: Literal["ANY"] = "ANY"
"""The kind of a local nothing types: an untyped value, checked against nothing."""

LocalKind = PortKind | Literal["ANY"]
"""A local's kind: a port kind, or ``ANY`` (no action port is ever ``ANY``)."""


class BlokLocalInput(ArgPortFields):
    """A local: blok-level form state that feeds a call, written only through ``bind`` on controls.

    A local is a port, typed like an action's argument: its ``key`` is the name the tree reads it
    by (``{iterations}``, never a reserved root), its ``kind`` says what the controls bound to it
    must write and what a task call may pass it to, its ``default`` is the value it starts with.
    A kept value that no longer fits the port is dropped.

    ``kind`` left out is ``ANY`` and is inferred from the tree (:func:`~arkitekt_spec.declare.blok.infer.resolve_scope`):
    from its default, then from the task argument it is passed to whole, then from the control
    bound to it. An ``ANY`` that is *given* is kept: an untyped value, which skips the bind and
    argument kind checks.
    """

    kind: LocalKind = Field(
        default=LOCAL_ANY,
        description="The port kind of the local, or ANY (an untyped value). Left out, it is inferred from the tree and ANY when nothing tells.",
    )
    persist: bool = Field(
        default=False,
        description="Remember the last input on this device (never on a server).",
    )


class BlokQueryInput(ActionModel):
    """A declared read: a GraphQL query on a service, re-run when its variables change."""

    key: str = Field(
        min_length=1,
        description="Its name: the blok reads it as `queries.<key>` (status, value, error, refetching, fetching_more).",
    )
    service: str = Field(
        min_length=1, description="The service it runs on, by its key ('mikro')."
    )
    document: str = Field(
        min_length=1, description="One GraphQL `query` operation; never a mutation."
    )
    variables: tuple[ActionArgumentInput, ...] = Field(
        default=(),
        description="Its variables, each an expression over args, locals and dependencies (as a call argument is stored).",
    )
    poll: float | None = Field(
        default=None,
        gt=0,
        description="Re-run every this many seconds, besides when its variables change.",
    )
    more: str | None = Field(
        default=None,
        description="The list field of its result that `queries.<key>.fetch_more(...)` appends new pages to, as a dotted path into the data (`positions`, `images.items`). A query without it cannot fetch more.",
    )
    debounce: int | None = Field(
        default=None,
        ge=0,
        description="Milliseconds its variables must stay unchanged before it re-runs; the vocabulary's default when absent, 0 for at once.",
    )
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)


class BlokSubscriptionInput(ActionModel):
    """A declared stream: a GraphQL subscription on a service, re-subscribed when its variables change."""

    key: str = Field(
        min_length=1,
        description="Its name: the blok reads it as `subscriptions.<key>` (status, value, error).",
    )
    service: str = Field(
        min_length=1, description="The service it runs on, by its key."
    )
    document: str = Field(
        min_length=1, description="One GraphQL `subscription` operation."
    )
    variables: tuple[ActionArgumentInput, ...] = Field(
        default=(), description="Its variables, as a query's."
    )
    keep: int | None = Field(
        default=None,
        ge=1,
        description="Keep the last this many payloads as a list; the latest only when absent.",
    )
    history: str | None = Field(
        default=None,
        description="A declared query to replay from while travelling; without it the value at travel start shows, stale.",
    )
    debounce: int | None = Field(
        default=None,
        ge=0,
        description="Milliseconds its variables must stay unchanged before it re-subscribes; as a query's.",
    )
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)


class BlokDemoInput(ActionModel):
    """What a preview renders the blok with, mirroring the roots it reads. Never what it shows live."""

    deps: JSONSerializable | None = Field(
        default=None,
        description="Per dependency key (`self` included), its states and tasks: `{self: {arm: {joints: [...]}}}`.",
    )
    args: JSONSerializable | None = Field(
        default=None, description="What it is opened on."
    )
    task: JSONSerializable | None = Field(
        default=None,
        description="The task record it is about (task and action bloks, action logos).",
    )
    queries: JSONSerializable | None = Field(
        default=None, description="Per declared query, the value it answers."
    )
    subscriptions: JSONSerializable | None = Field(
        default=None, description="Per declared subscription, its value."
    )
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)


class BlokImplementationInput(BlokRules, ActionModel):
    """Which locks does the agent provide in general"""

    key: str = Field(description="The key of this Blok implementation.")
    dependencies: Annotated[tuple[AgentDependencyInput, ...], GraphQLDefault("[]")] = (
        Field(default=(), description="The dependencies required by this Blok.")
    )
    "The dependencies required by this Blok.\nDefault: []"
    components: tuple["ComponentNodeInput", ...] | None = Field(
        default=None,
        description="The UI component tree blueprint for this Blok, unless it is sent as its `source`.",
    )
    source: str | None = Field(
        default=None,
        description="The Blok as BSX, parsed by the server into its component tree: three times fewer bytes than the tree. Exactly one of `components` and `source` is sent.",
    )
    catalog: str | None = Field(
        default=None,
        description="The catalog the blok is written for: the address it is published at (`https://arkitekt.live/catalogs/orkestrator/v1`), or the name of one registered in the organization. The base catalog, which every renderer draws, when absent.",
    )
    description: str | None = Field(
        default=None,
        description="A human-readable description about this Blok's purpose and functionality.",
    )
    context: Annotated[ComponentContext, GraphQLDefault("PANEL")] = Field(
        default=ComponentContext.PANEL,
        description="What draws it, as its `<Blok context=...>` says (the server holds the two to agree): PANEL for panels and dashboards, SCENE for a 3D view (one Scene), LOGO for a logo (one Logo).",
    )
    default: Annotated[bool, GraphQLDefault("false")] = Field(
        default=False,
        description="Whether this Blok is its agent's default for its context. A newly declared default replaces the previous one.",
    )
    for_model: str | None = Field(
        validation_alias=AliasChoices("for_model", "forModel"),
        serialization_alias="forModel",
        default=None,
        description="The model ('sha256:...') this Blok decorates: viewers showing that model offer this Blok at `for_node`. PANEL bloks only.",
    )
    for_node: str | None = Field(
        validation_alias=AliasChoices("for_node", "forNode"),
        serialization_alias="forNode",
        default=None,
        description="The node of `for_model` this Blok attaches to; the model's root when absent.",
    )
    args: tuple["ArgPortInput", ...] | None = Field(
        default=None,
        description="The items this Blok is opened for, declared like an action's args and read under `args.<key>`. A UI offers the Blok on any item its args accept. PANEL bloks only.",
    )
    vocab: Literal[2] = Field(
        description="The blok language version the blok speaks; v2 is the only one."
    )
    catalog_minor: int | None = Field(
        validation_alias=AliasChoices("catalog_minor", "catalogMinor"),
        serialization_alias="catalogMinor",
        default=None,
        ge=0,
        description="The minor of its catalog the blok needs: the newest `since` among the components and props it uses. Absent when the first one does.",
    )
    demo: BlokDemoInput | None = Field(
        default=None, description="What a preview renders it with."
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ChoiceInput(ActionModel):
    """
    A choice is a value that can be selected in a dropdown.

    It is composed of a value, a label, and a description. The value is the
    value that is returned when the choice is selected. The label is the
    text that is displayed in the dropdown. The description is the text
    that is displayed when the user hovers over the choice.

    """

    value: Any = Field(
        description="The value of the choice (any JSON value); must fit the port's kind. This is the value that is returned when the choice is selected"
    )
    label: str = Field(
        description="The label of the choice. This is the text that is displayed in the UI"
    )
    image: str | None = Field(
        default=None,
        description="The image of the choice. This is the image that is displayed in the UI (must be a URL)",
    )
    description: str | None = Field(
        default=None,
        description="The description of the choice. This is the text that is displayed in the UI when the user hovers over the choice",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ComponentNodeInput(ActionModel):
    """An abstract structural visual element inside a Blok blueprint manifest."""

    id: str = Field(
        description="Unique structural string identifying this node instance inside the flat workspace layout tree."
    )
    component: str = Field(
        description="The type indicator token matching your Electron app's registered catalog specs (e.g. 'Slider')."
    )
    props: tuple["ComponentPropInput", ...] | None = Field(
        default=None,
        description="The collection of static values, state pointers, or action endpoints assigned to this component.",
    )
    children: tuple["ComponentNodeInput", ...] | None = Field(
        default=None,
        description="Flat adjacency pointer list mapping out IDs nested inside this specific component layer.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ComponentPropInput(ActionModel):
    """A single key-value prop configuration for a component layout node."""

    key: str = Field(
        description="The prop key name matching the target UI catalog constraint."
    )
    static_value: JSONSerializable | None = Field(
        validation_alias=AliasChoices("static_value", "staticValue"),
        serialization_alias="staticValue",
        default=None,
        description="A raw scalar or JSON-stringified literal configuration parameter (e.g. '40x' or True).",
    )
    dynamic_value: "DynamicValueInput | None" = Field(
        validation_alias=AliasChoices("dynamic_value", "dynamicValue"),
        serialization_alias="dynamicValue",
        default=None,
        description="A reactive state data-binding rule.",
    )
    declares_value: str | None = Field(
        validation_alias=AliasChoices("declares_value", "declaresValue"),
        serialization_alias="declaresValue",
        default=None,
        description="If set, this prop declares a new 'value' in the Blok state that can be referenced by other props or actions. The value of this field should be the name of the declared value (e.g., 'selected_user').",
    )
    agent_call: AgentProbeInput | None = Field(
        validation_alias=AliasChoices("agent_call", "agentCall"),
        serialization_alias="agentCall",
        default=None,
        description="Defines an imperative interactive network action callback loop if this prop should trigger an agent interaction.",
    )
    util_call: "UtilCallInput | None" = Field(
        validation_alias=AliasChoices("util_call", "utilCall"),
        serialization_alias="utilCall",
        default=None,
        description="A function the renderer evaluates for the prop's value, or, in a callback prop, the effect it runs (ui.copy, task.answer, query.refetch, query.fetch_more).",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


#: The contexts an action has a blok for, one each.
ACTION_BLOK_CONTEXTS = frozenset(
    {ComponentContext.PANEL.value, ComponentContext.SCENE.value}
)


class ActionBlokInput(ActionBlokRules, ActionModel):
    """An action's own blok: how a client shows a run of it in one context. It has no name, is never
    listed on its own, and names devices only by the action's dependency keys."""

    context: Annotated[ComponentContext, GraphQLDefault("PANEL")] = Field(
        default=ComponentContext.PANEL,
        description="Where a client shows the run with it, as its `<Blok context=...>` says: PANEL in a task panel, SCENE as a 3D view (a `Scene`, or a `Space` placing the run's dependencies in a room whose layout is shared).",
    )
    phase: Literal["RUN", "ASSIGN"] = Field(
        default="RUN",
        # Never written for a run's blok: it keeps the bytes it had before there were phases,
        # which an older takt or kabinet (strict readers) accepts.
        exclude_if=lambda phase: phase == "RUN",
        description="When a client shows it, as its `<Blok kind=...>` says: RUN for a run of the action (kind action; it reads the run as `task`), ASSIGN before one, to start it (kind assign; no `task`; `<args />` places the argument form, `assign.start()` starts the run). One blok per context and phase. Sent only for ASSIGN.",
    )
    components: tuple["ComponentNodeInput", ...] | None = Field(
        default=None,
        description="The UI component tree, unless the blok is sent as its `source`.",
    )
    source: str | None = Field(
        default=None,
        description="The blok as BSX, parsed by the server into its component tree. Exactly one of `components` and `source` is sent.",
    )
    catalog: str | None = Field(
        default=None,
        description="The catalog the blok is written for: the address it is published at (`https://arkitekt.live/catalogs/orkestrator/v1`), or the name of one registered in the organization. The base catalog, which every renderer draws, when absent.",
    )
    description: str | None = Field(
        default=None, description="What the blok shows of a run."
    )
    vocab: Literal[2] = Field(
        description="The blok language version the blok speaks; v2 is the only one."
    )
    catalog_minor: int | None = Field(
        validation_alias=AliasChoices("catalog_minor", "catalogMinor"),
        serialization_alias="catalogMinor",
        default=None,
        ge=0,
        description="The minor of its catalog the blok needs: the newest `since` among the components and props it uses. Absent when the first one does.",
    )
    demo: BlokDemoInput | None = Field(
        default=None, description="What a preview renders it with."
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class AskBlokInput(AskBlokRules, ActionModel):
    """A blok an action asks a person through (an ``@ask`` method of an interactions
    protocol): declared with the action, made once at registration, and the only kind of ask a
    task may hold on unless its action declares ``dynamic_asks``. It reads the run as ``task``,
    what it is opened on as ``args.<key>`` and the agent as ``self``, and answers with
    ``task.answer(values: {...})``, keyed by its ``returns``."""

    key: str = Field(
        description="What a task names it by: `<parameter>.<method>` of the action's interactions protocol."
    )
    description: str | None = Field(
        default=None,
        description="What it asks, in a sentence: the hold's message wherever the ask is listed.",
    )
    components: tuple["ComponentNodeInput", ...] | None = Field(
        default=None,
        description="The UI component tree, unless the blok is sent as its `source`.",
    )
    source: str | None = Field(
        default=None,
        description="The blok as BSX, parsed by the server into its component tree. Exactly one of `components` and `source` is sent.",
    )
    catalog: str | None = Field(
        default=None,
        description="The catalog the blok is written for: the address it is published at (`https://arkitekt.live/catalogs/orkestrator/v1`), or the name of one registered in the organization. The base catalog, which every renderer draws, when absent.",
    )
    args: tuple["ArgPortInput", ...] = Field(
        default=(),
        description="What it is opened on, read under `args.<key>`: the method's parameters.",
    )
    returns: tuple["ReturnPortInput", ...] = Field(
        default=(), description="What an answer holds: the method's return."
    )
    dependencies: tuple[AgentDependencyInput, ...] = Field(
        default=(),
        description="The agents it reads or calls besides `self`, as `deps.<key>`: bound when it is shown, to the task's own when they satisfy it.",
    )
    vocab: Literal[2] = Field(
        description="The blok language version the blok speaks; v2 is the only one."
    )
    catalog_minor: int | None = Field(
        validation_alias=AliasChoices("catalog_minor", "catalogMinor"),
        serialization_alias="catalogMinor",
        default=None,
        ge=0,
        description="The minor of its catalog the blok needs: the newest `since` among the components and props it uses. Absent when the first one does.",
    )
    demo: BlokDemoInput | None = Field(
        default=None, description="What a preview renders it with."
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class InformBlokInput(InformBlokRules, ActionModel):
    """A blok an action shows a person while its task goes on (an ``@inform`` method of an
    interactions protocol): declared with the action, made once at registration, and the only
    kind of inform a task may show unless its action declares ``dynamic_informs``. It reads the
    run as ``task``, what it is opened on as ``args.<key>`` and the agent as ``self``; nothing
    waits on it, so it answers nothing."""

    key: str = Field(
        description="What a task names it by: `<parameter>.<method>` of the action's interactions protocol."
    )
    description: str | None = Field(
        default=None,
        description="What it shows, in a sentence: the inform's message wherever it is listed.",
    )
    components: tuple["ComponentNodeInput", ...] | None = Field(
        default=None,
        description="The UI component tree, unless the blok is sent as its `source`.",
    )
    source: str | None = Field(
        default=None,
        description="The blok as BSX, parsed by the server into its component tree. Exactly one of `components` and `source` is sent.",
    )
    catalog: str | None = Field(
        default=None,
        description="The catalog the blok is written for: the address it is published at (`https://arkitekt.live/catalogs/orkestrator/v1`), or the name of one registered in the organization. The base catalog, which every renderer draws, when absent.",
    )
    args: tuple["ArgPortInput", ...] = Field(
        default=(),
        description="What it is opened on, read under `args.<key>`: the method's parameters.",
    )
    dependencies: tuple[AgentDependencyInput, ...] = Field(
        default=(),
        description="The agents it reads or calls besides `self`, as `deps.<key>`: bound when it is shown, to the task's own when they satisfy it.",
    )
    vocab: Literal[2] = Field(
        description="The blok language version the blok speaks; v2 is the only one."
    )
    catalog_minor: int | None = Field(
        validation_alias=AliasChoices("catalog_minor", "catalogMinor"),
        serialization_alias="catalogMinor",
        default=None,
        ge=0,
        description="The minor of its catalog the blok needs: the newest `since` among the components and props it uses. Absent when the first one does.",
    )
    demo: BlokDemoInput | None = Field(
        default=None, description="What a preview renders it with."
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class DefinitionInput(DefinitionRules, ActionModel):
    """A definition

    Definitions are the building implementation for Actions and provide the
    information needed to create a action. They are primarly composed of a name,
    a description, and a list of ports.

    Definitions provide a protocol of input and output, and do not contain
    any information about the actual implementation of the action ( this is handled
    by a implementation that implements a action).

    """

    description: str | None = Field(
        default=None,
        description="The description of the definition. This is the text that is displayed in the UI",
    )
    collections: Annotated[tuple[str, ...], GraphQLDefault("[]")] = Field(
        default=(),
        description="The collections of the definition. This is used to group definitions together in the UI",
    )
    "The collections of the definition. This is used to group definitions together in the UI\nDefault: []"
    key: str = Field(
        description="The key of the definition. This is used to uniquely identify the definition"
    )
    version: str = Field(
        description="The version of the definition. This is used to differentiate if the underyling algorithm has changed, i.e we would expect different results for the same input"
    )
    name: str = Field(
        description="The name of the actions. This is used to uniquely identify the definition"
    )
    stateful: Annotated[bool, GraphQLDefault("False")] = Field(
        default=False,
        description="Whether the definition is stateful or not. If the definition is stateful, it can be used to create a stateful action. If the definition is not stateful, it cannot be used to create a stateful action",
    )
    "Whether the definition is stateful or not. If the definition is stateful, it can be used to create a stateful action. If the definition is not stateful, it cannot be used to create a stateful action\nDefault: False"
    pure: Annotated[bool, GraphQLDefault("False")] = Field(
        default=False,
        description="Whether the action is pure: same args always produce the same result and no side effects — its results are replayable/cacheable. Implies idempotent. Incompatible with stateful and with a PHYSICAL effect class.",
    )
    "Whether the action is pure: same args always produce the same result and no side effects — its results are replayable/cacheable. Implies idempotent. Incompatible with stateful and with a PHYSICAL effect class.\nDefault: False"
    idempotent: Annotated[bool, GraphQLDefault("False")] = Field(
        default=False,
        description="Whether the action is idempotent: safe to run multiple times with the same args without changing the outcome — on ambiguous executor loss it may be freely re-dispatched.",
    )
    "Whether the action is idempotent: safe to run multiple times with the same args without changing the outcome — on ambiguous executor loss it may be freely re-dispatched.\nDefault: False"
    allow_probe: Annotated[bool, GraphQLDefault("False")] = Field(
        validation_alias=AliasChoices("allow_probe", "allowProbe"),
        serialization_alias="allowProbe",
        default=False,
        description="Whether the action may be invoked as a probe: zero persistence, redis-held state, no history/replay/recovery. Only actions declaring this are callable via the call mutation.",
    )
    "Whether the action may be invoked as a probe: zero persistence, redis-held state, no history/replay/recovery. Only actions declaring this are callable via the call mutation.\nDefault: False"
    catalogs: Annotated[tuple[str, ...], GraphQLDefault("[]")] = Field(
        default=(),
        description="Names of the UI catalogs that extend the base catalog (`base@1`, always applied) for this definition's effect and validator calls. Unknown names yield an unknown_catalog warning; conflicting operation definitions across catalogs are a registration error.",
    )
    "Names of the UI catalogs that extend the base catalog (`base@1`, always applied) for this definition's effect and validator calls. Unknown names yield an unknown_catalog warning; conflicting operation definitions across catalogs are a registration error.\nDefault: []"
    protocols: Annotated[tuple[str, ...], GraphQLDefault("[]")] = Field(
        default=(),
        # Never written when empty, in any dump: a definition without hints is then
        # the bytes it was before hints existed, which every strict reader of
        # definitions that predates them (an older takt, kabinet's inspection
        # import) still accepts, and an agent's hash does not move.
        exclude_if=lambda protocols: not protocols,
        description="Where this action means to hook in, as plain names (`on_scene_annotation`): a hint for whoever fires that hook, never a contract. The server stores them beside the ones it infers and checks nothing; a caller still matches the ports itself. Not part of the action's identity, so changing them does not change its hash.",
    )
    "Where this action means to hook in, as plain names: a hint, never a contract. Not part of the hash.\nDefault: []"
    bloks: Annotated[tuple[ActionBlokInput, ...], GraphQLDefault("[]")] = Field(
        default=(),
        # Never written when empty, like `protocols`: a definition without bloks is the bytes it
        # was before actions had any, which an older takt or kabinet (strict readers) accepts.
        exclude_if=lambda bloks: not bloks,
        description="The action's own bloks, at most one per context: how a client shows a run of it (PANEL in a task panel, SCENE a 3D view, as a `Space` placing the run's dependencies), and one per context for starting one (phase ASSIGN). They name devices only by the action's dependency keys. Stored with the action, never listed on their own, and not part of its hash.",
    )
    "The action's own bloks, one per context. Not part of the hash; never dumped when empty."

    @model_validator(mode="after")
    def _one_blok_per_context(self) -> Self:
        """An action has one blok per context and phase: the one a client picks for where it shows the run, or its start."""
        slots = [
            (blok.phase, ComponentContext(blok.context).value) for blok in self.bloks
        ]
        twice = next((slot for slot in slots if slots.count(slot) > 1), None)
        if twice is not None:
            phase = "assign " if twice[0] == "ASSIGN" else ""
            raise ValueError(
                f"Definition {self.key}: the {phase}{twice[1].lower()} blok is given twice; an action has one {phase}blok per context"
            )
        return self

    port_groups: Annotated[tuple["PortGroupInput", ...], GraphQLDefault("[]")] = Field(
        validation_alias=AliasChoices("port_groups", "portGroups"),
        serialization_alias="portGroups",
        default=(),
        description="The port groups of the definition. This is used to group ports together in the UI",
    )
    "The port groups of the definition. This is used to group ports together in the UI\nDefault: []"
    args: Annotated[tuple[ArgPortInput, ...], GraphQLDefault("[]")] = Field(
        default=(),
        description="The args of the definition. This is the input ports of the definition",
    )
    "The args of the definition. This is the input ports of the definition\nDefault: []"
    returns: Annotated[tuple["ReturnPortInput", ...], GraphQLDefault("[]")] = Field(
        default=(),
        description="The returns of the definition. This is the output ports of the definition",
    )
    "The returns of the definition. This is the output ports of the definition\nDefault: []"
    kind: ActionKind = Field(
        description="The kind of the definition. This is the type of the definition. Can be either a function or a generator"
    )
    is_test_for: Annotated[tuple["TestTargetInput", ...], GraphQLDefault("[]")] = Field(
        validation_alias=AliasChoices("is_test_for", "isTestFor"),
        serialization_alias="isTestFor",
        default=(),
        description="The actions this definition is a test for, each identified by hash or by (app, key, version).",
    )
    "The actions this definition is a test for, each identified by hash or by (app, key, version).\nDefault: []"
    is_dev: Annotated[bool, GraphQLDefault("False")] = Field(
        validation_alias=AliasChoices("is_dev", "isDev"),
        serialization_alias="isDev",
        default=False,
        description="Whether the definition is a dev definition or not. If the definition is a dev definition, it can be used to create a dev action. If the definition is not a dev definition, it cannot be used to create a dev action",
    )
    "Whether the definition is a dev definition or not. If the definition is a dev definition, it can be used to create a dev action. If the definition is not a dev definition, it cannot be used to create a dev action\nDefault: False"
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class DescriptorInput(ActionModel):
    """A single runtime descriptor key/value pair carried by a candidate object."""

    key: str = Field(description="The descriptor key, e.g. 'axes'.")
    value: Any = Field(description="The descriptor value. Any JSON-serializable value.")
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class DynamicValueInput(ActionModel):
    """A bound state pointer referencing a variable inside a Blok state instance."""

    literal: str | None = Field(
        default=None,
        description="A static fallback literal value (serialized string or JSON primitive) used when `path` does not resolve.",
    )
    path: str | None = Field(
        default=None,
        description="JSON Pointer to a variable inside the Blok's isolated data model (e.g., '/microscope/exposure').",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class EffectInput(EffectRules, ActionModel):
    """
    An effect is a way to modify a port based on a condition. For example,
    you could have an effect that hides the port if another port meets a condition,
    e.g. when the user selects a certain option in a dropdown, another port is hidden.

    The condition is a pure blok UtilCall (`call`) evaluated client-side against the
    catalog; it must return a boolean deciding whether the effect applies. `dependencies`
    is the authoritative list of other ports the call may reference (plus `value` for the
    port's own value).
    """

    call: "UtilCallInput" = Field(
        description="The pure blok UtilCall, evaluated client-side against the catalog, that decides whether the effect applies. It must return a boolean. Argument value_paths may only reference names listed in `dependencies`, plus `value` for the port's own value."
    )
    dependencies: Annotated[tuple[str, ...], GraphQLDefault("[]")] = Field(
        default=(),
        description="The form-field subscription list of the effect: the keys of the other ports whose values the call may reference. This list is authoritative: a value_path in the call may only reference these names (plus `value` for the port's own value). Use the .. syntax to traverse the tree of ports, e.g. 'foo..bar' for the child 'bar' of port 'foo'.",
    )
    "The form-field subscription list of the effect: the keys of the other ports whose values the call may reference. This list is authoritative: a value_path in the call may only reference these names (plus `value` for the port's own value). Use the .. syntax to traverse the tree of ports, e.g. 'foo..bar' for the child 'bar' of port 'foo'.\nDefault: []"
    message: str | None = Field(
        default=None,
        description="The message to display when the effect is applied (if it is a message effect)",
    )
    kind: EffectKind = Field(
        description="The kind of the effect. Can be either message, hide or custom"
    )
    fade: Annotated[bool, GraphQLDefault("True")] = Field(
        default=True,
        description="Whether to fade out the port when the effect is applied (if it is a hide effect)",
    )
    "Whether to fade out the port when the effect is applied (if it is a hide effect)\nDefault: True"
    source: str | None = Field(
        default=None,
        description="The authoring expression the call was compiled from (informational; never parsed or validated by the server).",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class AssetKind(str, Enum):
    """What a file an app registers as an asset is."""

    MODEL_3D = "MODEL_3D"
    """A 3D model: a binary glTF (GLB) file, shown by a scene blok."""
    IMAGE = "IMAGE"
    """An image: a PNG, JPEG or WebP file."""
    CAD = "CAD"
    """A file to make a part from: STEP, STL or 3MF. Downloaded, never drawn."""
    FRAME = "FRAME"
    """One self-contained HTML file a ``<Frame>`` runs sandboxed."""

    @property
    def label(self) -> str:
        """The kind as it is said: ``3D model``, ``image``."""
        return {
            "MODEL_3D": "3D model",
            "IMAGE": "image",
            "CAD": "CAD file",
            "FRAME": "frame",
        }[self.value]


#: The longest ``source`` an asset may name.
ASSET_SOURCE_MAX_LENGTH = 2000


def is_asset_source(source: str) -> bool:
    """Whether ``source`` is a URL an asset may be fetched from: https, and not overlong."""
    return (
        source.startswith("https://")
        and len("https://") < len(source) <= ASSET_SOURCE_MAX_LENGTH
    )


class AssetInput(ActionModel):
    """A file an agent brings with it: the name its bloks call it by, and what the bytes are."""

    name: str = Field(
        description="The name bloks refer to the asset by, as in `@self.assets.<name>`. Unique within the agent.",
    )
    kind: AssetKind = Field(description="What the file is.")
    ref: str = Field(
        description="'sha256:' and the hex SHA-256 of the file's exact bytes.",
    )
    size: int | None = Field(
        default=None,
        description="The size of the file in bytes. Required unless the asset names a `source`: an agent knows the size of a file it holds.",
    )
    source: str | None = Field(
        default=None,
        description="The https URL the file can be fetched from. Given instead of holding the file: the agent uploads nothing, an admin's client fetches it.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )

    @model_validator(mode="after")
    def _held_or_sourced(self) -> "AssetInput":
        if self.source is not None and not is_asset_source(self.source):
            raise ValueError(
                f"Asset {self.name!r}: a source is an https URL of at most {ASSET_SOURCE_MAX_LENGTH} characters"
            )
        if (self.size is None and self.source is None) or (
            self.size is not None and self.size <= 0
        ):
            raise ValueError(f"Asset {self.name!r}: an asset has a size")
        return self


class AgentSlotInput(ActionModel):
    """A slot an agent declares: one place on it to put one thing."""

    name: str = Field(min_length=1, description="'in', 'out', 'tips'")
    affine_matrix: tuple[tuple[float, ...], ...] | None = Field(
        validation_alias=AliasChoices("affine_matrix", "affineMatrix"),
        serialization_alias="affineMatrix",
        default=None,
        description="Where a thing's base centre goes, fixed in the agent's frame (a contract: the agent never moves it): a 4x4 affine matrix, row-major, in meters with Y up. Null with an `anchor`: nowhere fixed.",
    )
    extent: tuple[float, float, float] | None = Field(
        default=None,
        description="[x, y, z] in meters: its box, centred on its origin and rising from it. Null: a point, fit unchecked.",
    )
    seat_tolerance: float | None = Field(
        validation_alias=AliasChoices("seat_tolerance", "seatTolerance"),
        serialization_alias="seatTolerance",
        default=None,
        description="Set: a thing seats in it, its width and depth matching the box's within this many meters, no taller. Null: anything that fits in the box.",
    )
    anchor: str | None = Field(
        default=None,
        description="The `Anchor` of its scene blok it is drawn at. Without a pose as well, no route ends there.",
    )
    reachable_when: tuple[RouteStateRequirementInput, ...] | None = Field(
        validation_alias=AliasChoices("reachable_when", "reachableWhen"),
        serialization_alias="reachableWhen",
        default=None,
        description="What the agent's own state must hold for a route to end at its pose. Null: always.",
    )
    locks: tuple[str, ...] | None = Field(
        default=None,
        description="The agent's locks whoever reaches into it needs. Null: none.",
    )


class AgentReachInput(ActionModel):
    """What an agent could reach in theory, in its own frame: a shell (`outer`) or a box (`extent`)."""

    outer: float | None = Field(
        default=None,
        description="A shell's radius, in meters, around its centre (an arm's shoulder).",
    )
    inner: float | None = Field(
        default=None,
        description="In meters: closer to a shell's centre than this it cannot reach.",
    )
    extent: tuple[float, float, float] | None = Field(
        default=None,
        description="[x, y, z] in meters: a box (a gantry's), centred on its origin and rising from it.",
    )
    affine_matrix: tuple[tuple[float, ...], ...] | None = Field(
        validation_alias=AliasChoices("affine_matrix", "affineMatrix"),
        serialization_alias="affineMatrix",
        default=None,
        description="Where the shell's centre or the box's origin is in the agent's frame: a 4x4 affine matrix, row-major, in meters with Y up. Null: the frame's origin.",
    )


class AgentRangeInput(ActionModel):
    """Where a movable agent's body may go within its frame: a box."""

    extent: tuple[float, float, float] = Field(
        description="[x, y, z] in meters: a box, centred on its origin and rising from it.",
    )
    affine_matrix: tuple[tuple[float, ...], ...] | None = Field(
        validation_alias=AliasChoices("affine_matrix", "affineMatrix"),
        serialization_alias="affineMatrix",
        default=None,
        description="Where the box's origin is in the agent's frame: a 4x4 affine matrix, row-major, in meters with Y up. Null: the frame's origin.",
    )


class PlaceRequirementInput(ActionModel):
    """Where something must be before an implementation runs. Unmet holds the task."""

    kind: Literal["AT", "FILLED"] = Field(
        description="AT: the thing is in the slot; FILLED: the slot is filled with the label."
    )
    thing: str | None = Field(
        default=None, description="AT: the dependency key of the thing."
    )
    owner: str = Field(
        description="Whose slot: a dependency key, or `self` (the agent that runs it)."
    )
    slot: str = Field(description="The slot's name.")
    label: str | None = Field(default=None, description="FILLED: what fills it.")


class ImplementAgentInput(AgentRules, ActionModel):
    """Implement an agent with the given implementations, states and locks. This will create the agent if it doesn't exist and update it if it does exist."""

    name: str | None = Field(
        default=None,
        description="The name of the agent. This is used to identify the agent in the system.",
    )
    description: str | None = Field(
        default=None,
        description="What this agent is, in a sentence. Omitting it leaves whatever the agent already has, unlike `name`, which falls back to the client id.",
    )
    states: tuple["StateImplementationInput", ...] | None = Field(
        default=None,
        description="The states of the agent. This is used to specify the initial states of the agent",
    )
    implementations: tuple["ImplementationInput", ...] | None = Field(
        default=None,
        description="The implementations of the agent. This is used to specify the initial implementations of the agent",
    )
    locks: tuple["LockImplementationInput", ...] | None = Field(
        default=None,
        description="The locks of the agent. This is used to specify which resources the agent needs to run",
    )
    bloks: tuple[BlokImplementationInput, ...] | None = Field(
        default=None,
        description="The blocks of the agent. This is used to specify the initial blocks of the agent",
    )
    assets: tuple[AssetInput, ...] | None = Field(
        default=None,
        description="The files the agent brings with it, by name. The agent uploads the ones the server does not hold yet.",
    )
    slots: tuple[AgentSlotInput, ...] | None = Field(
        default=None,
        description="Its slots: places on it to put one thing each. Replaces the ones it declared before.",
    )
    footprint: tuple[float, float, float] | None = Field(
        default=None,
        description="[x, y, z] in meters: the box it takes in a room, its origin the base centre of its frame.",
    )
    reach: AgentReachInput | None = Field(
        default=None,
        description="What it could reach in theory: outside is impossible, inside only maybe. Null: unknown, unchecked.",
    )
    movable: bool | None = Field(
        default=None,
        description="It moves within its frame and reports where its body is.",
    )
    range: AgentRangeInput | None = Field(
        default=None,
        description="Where its body may go in its frame (a rail). Null: unknown, unchecked.",
    )
    hash: str | None = Field(
        default=None,
        description="A unique hash of the agent definition. An agent can use this hash to check if its definition has changed and if it needs to update its implementations and states. This is used to optimize the update process by only updating the implementations and states that have changed.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class EstimatedRuntimeInput(ActionModel):
    """A formula for how long an implementation runs, in seconds, that the action query filters and sorts by."""

    call: "UtilCallInput" = Field(
        description="The pure blok UtilCall giving seconds, which the server compiles and the frontend evaluates: arithmetic over args/<port>/<descriptor key> of one structure argument and agent/<hardware>."
    )
    source: str | None = Field(
        default=None, description="The formula as its author wrote it."
    )
    ui_call: "UtilCallInput | None" = Field(
        default=None,
        description="A richer formula for the form, which only the frontend evaluates: any pure function, over args/<port>, args/<port>/<descriptor key> and agent/<hardware>.",
    )
    ui_source: str | None = Field(
        default=None, description="That formula as its author wrote it."
    )


class FitsInput(FitsRules, ActionModel):
    """What one implementation can handle of one argument: a formula over its descriptors and the agent's hardware."""

    port: str = Field(description="The key of the structure argument it is about.")
    call: "UtilCallInput" = Field(
        description="The pure blok UtilCall: a comparison of numbers, or several joined by logic.all/any. Its value_paths read value/<descriptor key> and agent/<hardware>."
    )
    source: str | None = Field(
        default=None, description="The formula as its author wrote it."
    )


class ImplementationInput(ImplementationRules, ActionModel):
    """A implementation is a blueprint for a action. It is composed of a definition, a list of dependencies, and a list of params."""

    definition: DefinitionInput = Field(
        description="The definition of the implementation. This is used to uniquely identify the implementation"
    )
    dependencies: Annotated[tuple[AgentDependencyInput, ...], GraphQLDefault("[]")] = (
        Field(
            default=(),
            description="The agent dependencies required by this implementation.",
        )
    )
    "The agent dependencies required by this implementation.\nDefault: []"
    interface: str = Field(
        description="The interface of the implementation. This is used to group implementations together in the UI",
    )
    params: Any | None = Field(
        default=None,
        description="The params of the implementation. This is used to pass parameters to the implementation",
    )
    instance_id: str | None = Field(
        validation_alias=AliasChoices("instance_id", "instanceId"),
        serialization_alias="instanceId",
        default=None,
        description="The instance id of the agent this implementation is bound to.",
    )
    locks: tuple[str, ...] | None = Field(
        default=None,
        description="The locks of the implementation. This is used to specify which resources the implementation needs to run",
    )
    optimistics: tuple["OptimisticInput", ...] | None = Field(
        default=None,
        description="The optimistics of the definition. This is used to optimistically set state values when the action is assigned, to provide a better user experience.",
    )
    manipulates: tuple[str, ...] | None = Field(
        default=None,
        description="The states that the implementation manipulates. This is used to identify which states are manipulated by the implementation, and can be use to enhance state safety in the system",
    )
    needs_token: Annotated[bool, GraphQLDefault("True")] = Field(
        validation_alias=AliasChoices("needs_token", "needsToken"),
        serialization_alias="needsToken",
        default=True,
        description="Whether Rekuest should mint a signed provenance token when this implementation is assigned. Default true (provenance-by-default); set false for trivial/internal tasks that never produce external provenance.",
    )
    "Whether Rekuest should mint a signed provenance token when this implementation is assigned. Default true (provenance-by-default); set false for trivial/internal tasks that never produce external provenance.\nDefault: True"
    provenance_audience: tuple[str, ...] | None = Field(
        validation_alias=AliasChoices("provenance_audience", "provenanceAudience"),
        serialization_alias="provenanceAudience",
        default=None,
        description="The downstream service(s) the provenance token should be scoped to (the token's `aud`). If omitted, Rekuest derives the audience from the structures the assignment acts on.",
    )
    effects: Annotated[Effects, GraphQLDefault("UNKNOWN")] = Field(
        default=Effects.UNKNOWN,
        description="What running this implementation again would do to the world. Informational only: shown to whoever decides about a lost task.",
    )
    "What running this implementation again would do to the world. Informational only: shown to whoever decides about a lost task.\nDefault: UNKNOWN"
    execution: Annotated[Execution, GraphQLDefault("PLAIN")] = Field(
        default=Execution.PLAIN,
        description="How this implementation runs: a WORKFLOW may call other actions and is resumed when its agent dies; a PLAIN one may not call other actions.",
    )
    "How this implementation runs: a WORKFLOW may call other actions and is resumed when its agent dies; a PLAIN one may not call other actions.\nDefault: PLAIN"
    code_hash: str | None = Field(
        validation_alias=AliasChoices("code_hash", "codeHash"),
        serialization_alias="codeHash",
        default=None,
        description="A hash of the implementation's code. A workflow is only resumed by an implementation with the same hash.",
    )
    logo: str | None = Field(
        default=None,
        description='The key of the agent\'s action logo blok (`<Blok kind="action" context="logo">`) that draws this action.',
    )
    asks: tuple[AskBlokInput, ...] | None = Field(
        default=None,
        description="The bloks this implementation asks a person through, declared up front: a task names one by its key.",
    )
    informs: tuple[InformBlokInput, ...] | None = Field(
        default=None,
        description="The bloks this implementation shows a person while a task goes on, declared up front: a task names one by its key.",
    )
    dynamic_asks: bool | None = Field(
        validation_alias=AliasChoices("dynamic_asks", "dynamicAsks"),
        serialization_alias="dynamicAsks",
        default=None,
        description="Whether a task may also ask through a blok made at ask time, or any blok of the organization. The server refuses it otherwise, and without the `rekuest_dynamic_ask` scope.",
    )
    fits: tuple[FitsInput, ...] | None = Field(
        default=None,
        description="What this implementation can handle, per argument. The server compiles each to a predicate: an action is not offered for an object no live implementation fits.",
    )
    place_requires: tuple[PlaceRequirementInput, ...] | None = Field(
        validation_alias=AliasChoices("place_requires", "placeRequires"),
        serialization_alias="placeRequires",
        default=None,
        description="Where its dependencies must be before it runs: a thing in a slot, a slot filled. Unmet holds the task.",
    )
    routes: tuple[RouteDeclarationInput, ...] | None = Field(
        default=None,
        description="The routes it moves things along: bound when used, shown as a forecast.",
    )
    teaches: TeachingInput | None = Field(
        default=None,
        description="Set: it teaches its agent a route between two slots, recorded when its task completes.",
    )
    estimated_runtime: EstimatedRuntimeInput | None = Field(
        validation_alias=AliasChoices("estimated_runtime", "estimatedRuntime"),
        serialization_alias="estimatedRuntime",
        default=None,
        description="How long this implementation runs, in seconds, for an object and the agent. The action query filters and sorts by it; the form shows it, or its richer ui formula.",
    )
    dynamic_informs: bool | None = Field(
        validation_alias=AliasChoices("dynamic_informs", "dynamicInforms"),
        serialization_alias="dynamicInforms",
        default=None,
        description="Whether a task may show a blok made at inform time, or any blok of the organization, while it goes on. The server refuses it otherwise, and without the `rekuest_dynamic_inform` scope.",
    )
    dynamic_calls: bool | None = Field(
        validation_alias=AliasChoices("dynamic_calls", "dynamicCalls"),
        serialization_alias="dynamicCalls",
        default=None,
        description="Whether a task may also call actions it found at run time, not only its declared dependencies. A WORKFLOW only; the server refuses it otherwise, and without the `rekuest_dynamic_call` scope.",
    )

    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class LockDefinitionInput(ActionModel):
    """Which locks does the agent provide in general"""

    key: str = Field(
        description="The key of the lock. This is used to uniquely identify the lock"
    )
    description: str | None = Field(default=None, description="Describe the lock a bit")
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class LockImplementationInput(ActionModel):
    """Which locks does the agent provide in general"""

    key: str = Field(description="The key of the lock implementation.")
    definition: LockDefinitionInput = Field(
        description="The lock definition this implementation fulfills."
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class OptimisticInput(ActionModel):
    """An optimistic is used to optimistically set state values when the action is assigned. This is used to provide a better user experience by optimistically setting state values when the action is assigned, instead of waiting for the action to be executed and the state to be updated. This will only ever happen on the frontend."""

    state: str = Field(
        description="The state to optimistically set when the action is assigned"
    )
    path: str | None = Field(
        default=None,
        description="Static JSON pointer into the state value to set. Mutually exclusive with `path_call`.",
    )
    path_call: "UtilCallInput | None" = Field(
        validation_alias=AliasChoices("path_call", "pathCall"),
        serialization_alias="pathCall",
        default=None,
        description="Pure UtilCall returning the pointer dynamically; may reference `args` (the assignment arguments). Mutually exclusive with `path`.",
    )
    accessor: str | None = Field(
        default=None,
        description="Static JSON pointer into the assignment args for the value to set; omitted: the whole args.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class PortGroupInput(ActionModel):
    """A Port Group is a group of ports that are related to each other. It is used to group ports together in the UI and provide a better user experience."""

    key: str = Field(
        description="The key of the port group. This is used to uniquely identify the port group"
    )
    title: str | None = Field(
        default=None, description="The title of the port group, displayed in the UI"
    )
    description: str | None = Field(
        default=None,
        description="The description of the port group, displayed in the UI",
    )
    effects: Annotated[tuple[EffectInput, ...], GraphQLDefault("[]")] = Field(
        default=(), description="The effects applied to the port group as a whole"
    )
    "The effects applied to the port group as a whole\nDefault: []"
    ports: Annotated[tuple[str, ...], GraphQLDefault("[]")] = Field(
        default=(),
        description="The keys of the root arg ports in this group; a port belongs to at most one group",
    )
    "The keys of the root arg ports in this group; a port belongs to at most one group\nDefault: []"
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class PortMatchInput(ActionModel):
    """A structural (and optionally object-level) match against a port. Purely
    structural fields target the port shape; the optional ``descriptors`` carry a concrete
    runtime object's key/value pairs, evaluated against the port's compiled requires
    micro-constraint to find actions the object can actually be passed to."""

    at: int | None = Field(default=None, description="The index of the port to match.")
    key: str | None = Field(default=None, description="The key of the port to match.")
    kind: PortKind | None = Field(
        default=None, description="The kind of the port to match."
    )
    identifier: str | None = Field(
        default=None, description="The identifier of the port to match."
    )
    nullable: bool | None = Field(
        default=None, description="Whether the port is nullable."
    )
    dimension: str | None = Field(
        default=None,
        description="The canonical pint dimensionality the port must have (QUANTITY wiring-compatibility key).",
    )
    descriptors: tuple[DescriptorInput, ...] | None = Field(
        default=None,
        description="Runtime descriptors of a candidate object, evaluated against the port's compiled requires micro-constraint. Omit for purely structural matching.",
    )
    children: tuple["PortMatchInput", ...] | None = Field(
        default=None, description="The matches for the children of the port to match."
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )

    @model_validator(mode="after")
    def _no_catalog_only_kind(self) -> "PortMatchInput":
        reject_catalog_only_kind(self.kind)
        return self


class ProvidesInput(ActionModel):
    """No documentation"""

    key: str = Field(
        description="The key of the provision: the descriptor name the constraint reads, matched verbatim as one flat key of the candidate object (any non-empty string, e.g. 'axes' or '@mikro/n_space_axes')"
    )
    operator: DescriptorOperator = Field(description="The operator for the provision")
    value: Any | None = Field(
        default=None,
        description="The value of the provision. This can be any JSON serializable value; IN/NOT_IN take a list, LTE/GTE a number, EXISTS none",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class RequiresInput(ActionModel):
    """No documentation"""

    key: str = Field(
        description="The key of the requirement: the descriptor name the constraint reads, matched verbatim as one flat key of the candidate object (any non-empty string, e.g. 'axes' or '@mikro/n_space_axes')"
    )
    operator: DescriptorOperator = Field(description="The operator for the requirement")
    value: Any | None = Field(
        default=None,
        description="The value of the requirement. This can be any JSON serializable value; IN/NOT_IN take a list, LTE/GTE a number, EXISTS none",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ReturnPortInput(PortRules, ActionModel):
    """A Port is a single input or output of an action, identified by its `key` and typed by its `kind`.

    STRUCTURE, MEMORY_STRUCTURE and INTERFACE ports carry an `identifier` of the form `@package/key`
    (e.g. `@mikro/image`); ports with the same identifier are compatible. LIST and DICT ports have one
    child (the item type), UNION ports two or more (the variants), MODEL ports one per field. ENUM ports
    declare `choices`. See docs/design/ports.md for the full table.
    """

    key: str = Field(
        description="The key of the port: unique among its siblings, free of '..', not 'value'. LIST/DICT item ports are conventionally keyed '...'."
    )
    label: str | None = Field(
        default=None,
        description="The label of the port. This is the text that is displayed in the UI",
    )
    kind: PortKind = Field(
        description="The kind of the port. This is the type of the port. Can be either int, string, structure, list, bool, dict, float, date, union or model"
    )
    description: str | None = Field(
        default=None,
        description="The description of the port. This is the text that is displayed in the UI when the user hovers over the port",
    )
    identifier: str | None = Field(
        default=None,
        description="The identifier of the port's type, of the form @package/key. Required for STRUCTURE, MEMORY_STRUCTURE and INTERFACE, where it is the only identity a value has; optional for MODEL and ENUM, where it names the class or enum the port was built from so that agents can map a value back to it.",
    )
    nullable: Annotated[bool, GraphQLDefault("False")] = Field(
        default=False,
        description="Whether the port is nullable or not. If the port is nullable, it can be set to null. If the port is not nullable, it cannot be set to null",
    )
    "Whether the port is nullable or not. If the port is nullable, it can be set to null. If the port is not nullable, it cannot be set to null\nDefault: False"
    effects: tuple[EffectInput, ...] | None = Field(
        default=None, description="The effects of the port"
    )
    choices: tuple[ChoiceInput, ...] | None = Field(
        default=None,
        description="The values the port accepts (required for ENUM; optional for INT, FLOAT, STRING). Rendered by CHOICE widgets.",
    )
    reference_unit: str | None = Field(
        validation_alias=AliasChoices("reference_unit", "referenceUnit"),
        serialization_alias="referenceUnit",
        default=None,
        description='For QUANTITY ports: the canonical/reference unit of the physical quantity, e.g. "volt" or "farad". It is the default selection and the key used to resolve the concrete quantity type; other units of the same dimension are still allowed.',
    )
    proposed_units: tuple[str, ...] | None = Field(
        validation_alias=AliasChoices("proposed_units", "proposedUnits"),
        serialization_alias="proposedUnits",
        default=None,
        description='For QUANTITY ports: units offered as a dropdown in the UI, e.g. ["pF", "nF", "uF"]. Proposals only — any unit of the same dimension remains valid input.',
    )
    dimension: str | None = Field(
        default=None,
        description='For QUANTITY ports: the pint dimensionality string, e.g. "[mass] * [length] ** 2 / [time] ** 3 / [current]". This is the wiring-compatibility key between quantity ports.',
    )
    children: tuple["ReturnPortInput", ...] | None = Field(
        default=None,
        description="The child ports (used for list, dict, union and model ports).",
    )
    widget: "ReturnWidgetInput | None" = Field(
        default=None,
        description="The return widget to use for this port, discriminated by `kind`.",
    )
    provides: tuple[ProvidesInput, ...] | None = Field(
        default=None,
        description="The provisions for the port. Provisions are key-value pairs that can be used to add additional metadata to a port. When using rekuest's action search, you can filter actions based on their port provisions",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


ReturnWidgetInput = Annotated[
    ChoiceReturnWidgetInput | CustomReturnWidgetInput, Field(discriminator="kind")
]


class StateAccessorInput(ActionModel):
    """No documentation"""

    option_key: OptionKey = Field(
        validation_alias=AliasChoices("option_key", "optionKey"),
        serialization_alias="optionKey",
        description="The part of the state accessor to use as the value for the assign widget (e.g. the key, the description, the logo, etc.)",
    )
    path: str | None = Field(
        default=None,
        description="Static JSON pointer into the state value ('/x/y'). Omit for the whole value. Mutually exclusive with `call`.",
    )
    call: "UtilCallInput | None" = Field(
        default=None,
        description="Pure UtilCall returning the pointer string dynamically. May reference `state`, `value` and the widget's `dependencies`. Mutually exclusive with `path`.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class StateDefinitionInput(ActionModel):
    """A state schema is a blueprint for a state. It is composed of a definition, a list of dependencies, and a list of params."""

    ports: tuple[ReturnPortInput, ...] = Field(
        description="The ports of the state schema. This is used to define the structure of the state"
    )
    name: str = Field(
        description="The name of the state schema. This is used to uniquely identify the state schema"
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class StateDemandInput(ActionModel):
    """Pure matching criteria for a state definition: hash short-circuits, port
    matches and protocols. Used directly by query filters and, wrapped in a
    StateDependencyInput, by dependency declarations."""

    hash: str | None = Field(
        default=None,
        description="The exact hash of the state definition. When set, matching short-circuits on the hash.",
    )
    key: str | None = Field(
        default=None,
        description="The state's identity key on the agent (defaults to the interface at registration).",
    )
    app: str | None = Field(
        default=None, description="The identifier of the app providing the state."
    )
    matches: tuple[PortMatchInput, ...] | None = Field(
        default=None,
        description="The matches the state definition's ports must satisfy.",
    )
    protocols: tuple[str, ...] | None = Field(
        default=None, description="Protocols (by name) the state must implement."
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class StateDependencyInput(ActionModel):
    """A named state requirement of a dependency: a slot key plus the demand the
    agent's state must satisfy, and resolution-lifecycle filters."""

    key: str = Field(
        description="The local slot key of this state requirement — callers reference it when assigning."
    )
    description: str | None = Field(
        default=None,
        description="The description of the dependency, why it is needed and what it is used for.",
    )
    demand: StateDemandInput | None = Field(
        default=None,
        description="The matching criteria the agent's state must satisfy (app/key preferred; matches loosen).",
    )
    optional: Annotated[bool, GraphQLDefault("False")] = Field(
        default=False,
        description="Whether the dependency is optional or not. If the dependency is optional, the agent doesn't have to provide it to be potentially callable",
    )
    "Whether the dependency is optional or not. If the dependency is optional, the agent doesn't have to provide it to be potentially callable\nDefault: False"
    allow_inactive: Annotated[bool, GraphQLDefault("True")] = Field(
        validation_alias=AliasChoices("allow_inactive", "allowInactive"),
        serialization_alias="allowInactive",
        default=True,
        description="Allow inactive nodes, defaults to true",
    )
    "Allow inactive nodes, defaults to true\nDefault: True"
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class StateImplementationInput(ActionModel):
    """A state implementation is a blueprint for a state. It is composed of a definition, a list of dependencies, and a list of params."""

    interface: str = Field(
        description="The key of the state implementation. This is used to uniquely identify the state implementation"
    )
    key: str | None = Field(
        default=None,
        description="The stable identity key of the state, matched by state demands. Defaults to the interface when omitted.",
    )
    app: str | None = Field(
        default=None,
        description="The identifier of the app providing this state. Defaults to the registering agent's app identifier when omitted.",
    )
    definition: StateDefinitionInput = Field(
        description="The schema of the state implementation. This is used to define the structure of the state"
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class TestTargetInput(ActionModel):
    """A test target: the action a test action tests, identified by exact hash or by an (app, key, version) coordinate. app defaults to the registering agent's app; omitting version matches every version."""

    hash: str | None = Field(
        default=None, description="The exact hash of the target action."
    )
    app: str | None = Field(
        default=None,
        description="The app identifier owning the target action. Defaults to the registering agent's app.",
    )
    key: str | None = Field(
        default=None,
        description="The key of the target action. Matches every version unless version is given.",
    )
    version: str | None = Field(
        default=None, description="Restrict a key target to one specific version."
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class UtilCallInput(ActionModel):
    """Defines a utility call that can be invoked within the system."""

    operation: str = Field(description="The utility function name to invoke.")
    arguments: tuple[ActionArgumentInput, ...] | None = Field(
        default=None,
        description="Key-value arguments map compiled for the target utility call.",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class ValidatorInput(ValidatorRules, ActionModel):
    """
    A validator for a port. `call` is a pure blok UtilCall evaluated client-side against the
    catalog; it must return a boolean meaning 'valid'. Other ports the call references must be
    listed in `dependencies` (the authoritative subscription list); `value` refers to the port's
    own value. Use the .. syntax when traversing the tree of ports.
    """

    call: UtilCallInput = Field(
        description="The pure blok UtilCall, evaluated client-side against the catalog, that validates the port value. It must return a boolean meaning 'valid'. Argument value_paths may only reference names listed in `dependencies`, plus `value` for the port's own value."
    )
    dependencies: Annotated[tuple[str, ...], GraphQLDefault("[]")] = Field(
        default=(),
        description="The form-field subscription list of the validator: the keys of the other ports whose values the call may reference. This list is authoritative: a value_path in the call may only reference these names (plus `value` for the port's own value). Use the .. syntax to traverse the tree of ports, e.g. 'foo..bar' for the child 'bar' of port 'foo'.",
    )
    "The form-field subscription list of the validator: the keys of the other ports whose values the call may reference. This list is authoritative: a value_path in the call may only reference these names (plus `value` for the port's own value). Use the .. syntax to traverse the tree of ports, e.g. 'foo..bar' for the child 'bar' of port 'foo'.\nDefault: []"
    label: str | None = Field(
        default=None, description="An optional human-readable label for the validator."
    )
    error_message: str | None = Field(
        validation_alias=AliasChoices("error_message", "errorMessage"),
        serialization_alias="errorMessage",
        default=None,
        description="The error message to display when the validation fails",
    )
    source: str | None = Field(
        default=None,
        description="The authoring expression the call was compiled from (informational; never parsed or validated by the server).",
    )
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


ActionArgumentInput.model_rebuild()
ActionDemandInput.model_rebuild()
ActionDependencyInput.model_rebuild()
AgentDependencyInput.model_rebuild()
ArgPortFields.model_rebuild()
ArgPortInput.model_rebuild()
BlokLocalInput.model_rebuild()
BlokImplementationInput.model_rebuild()
BlokAssignWidgetInput.model_rebuild()
ComponentNodeInput.model_rebuild()
ComponentPropInput.model_rebuild()
CustomAssignWidgetInput.model_rebuild()
CustomReturnWidgetInput.model_rebuild()
DefinitionInput.model_rebuild()
EffectInput.model_rebuild()
ImplementAgentInput.model_rebuild()
EstimatedRuntimeInput.model_rebuild()
FitsInput.model_rebuild()
ImplementationInput.model_rebuild()
OptimisticInput.model_rebuild()
PortMatchInput.model_rebuild()
ReturnPortInput.model_rebuild()
SearchAssignWidgetInput.model_rebuild()
StateAccessorInput.model_rebuild()
StateChoiceAssignWidgetInput.model_rebuild()

#: The fields of a definition that make up its identity, and so its hash.
#: Qualifiers and the like are deliberately absent: changing them must not make an
#: action a different action.
DEFINITION_HASH_KEYS: frozenset[str] = frozenset(
    {
        "name",
        "description",
        "args",
        "returns",
        "stateful",
        "is_test_for",
        "collections",
        "key",
        "version",
        "kind",
        "port_groups",
    }
)


def definition_hash(definition: DefinitionInput) -> str:
    """The stable identity of an action definition (stored by rekuest as ``Action.hash``).

    sha256 over the identity-bearing fields of the definition's plain (snake_case)
    dump, serialised with sorted keys. This is the rekuest server's algorithm; every
    producer and consumer computes it here rather than re-implementing it.
    """
    identity = {
        key: value
        for key, value in definition.model_dump().items()
        if key in DEFINITION_HASH_KEYS
    }
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
