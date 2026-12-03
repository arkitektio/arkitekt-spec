"""Print a stored v2 tree as BSX: the inverse of :func:`~arkitekt_spec.blok.bsx.parse_bsx`.

The contract is ``parse_bsx(to_bsx(tree)) == tree`` (with the same view). A tree the parser
could not have produced is refused rather than approximated: text that re-parses into a
different tree changes the blok silently on the next save. Operators are printed as
operators, ``str.template`` text and implicit ``Text`` nodes as text children, a
``className`` list or object as written.
"""

import json
import math
import re
from collections.abc import Sequence

from arkitekt_spec.actions import (
    ActionArgumentInput,
    AgentProbeInput,
    ComponentNodeInput,
    ComponentPropInput,
    UtilCallInput,
)
from arkitekt_spec.blok.bsx import (
    BLOK,
    CLASS_NAME,
    CLASSES_FUNCTION,
    DEPENDENCIES,
    FETCH_MORE_FUNCTION,
    FOREACH,
    LEGACY_IMPLICIT_TEXTS,
    LIKE,
    LOCAL_SUGAR,
    PICK_FUNCTION,
    REFETCH_FUNCTION,
    TEMPLATE_FUNCTION,
    TEXT_NODE,
    TEXT_VALUE,
)
from arkitekt_spec.blok.catalogs import BlokView, default_view
from arkitekt_spec.blok.declared import (
    LET_COMPONENT,
    LOCAL_COMPONENT,
    NAME_PROP,
    declared_dependencies,
)
from arkitekt_spec.blok.expr import AGENTS_ROOT, PICK_VERB, REFERENCE_SEPARATOR
from arkitekt_spec.blok.vocabulary import JSON, load_vocabulary

LINE_WIDTH = 100
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_IMPLICIT = re.compile(r"(?P<parent>.+)/#(?P<index>[0-9]+)")
_PLACEHOLDER = re.compile(r"\{\{|\}\}|\{([0-9]+)\}|[{}]")

# Precedence: higher binds tighter.
(
    _TERNARY,
    _COALESCE,
    _OR,
    _AND,
    _EQUALITY,
    _RELATION,
    _ADDITIVE,
    _MULTIPLICATIVE,
    _NOT,
    _ATOM,
) = range(1, 11)
_LOGICAL = {
    "logic.all": (_AND, " && "),
    "logic.any": (_OR, " || "),
    "logic.coalesce": (_COALESCE, " ?? "),
}
_ARITHMETIC = {
    "math.add": (_ADDITIVE, "+"),
    "math.sub": (_ADDITIVE, "-"),
    "math.mul": (_MULTIPLICATIVE, "*"),
    "math.div": (_MULTIPLICATIVE, "/"),
    "math.mod": (_MULTIPLICATIVE, "%"),
}
_COMPARISONS = {
    "cmp.eq": "==",
    "cmp.ne": "!=",
    "cmp.gt": ">",
    "cmp.gte": ">=",
    "cmp.lt": "<",
    "cmp.lte": "<=",
}


class _Printer:
    references: frozenset[str] = frozenset()
    """The keys of the `<dependencies>` the tree declares: what it reads through, bare."""
    custom: bool = False
    """Whether the tree is a custom blok: its bound agents (stored `deps.<key>`) are written `agents.<key>`."""

    def __init__(self, view: BlokView, indent: int) -> None:
        self.view = view
        self.indent = indent
        self.vocabulary = load_vocabulary()

    # -- nodes

    def node(
        self, node: ComponentNodeInput, derived: str, depth: int, lines: list[str]
    ) -> None:
        pad = " " * (self.indent * depth)
        attributes: list[str] = []
        if node.id != derived:
            if not self.vocabulary.is_explicit_id(node.id):
                raise ValueError(
                    f"<{node.component}>: the id {node.id!r} is neither explicit nor the one its place derives ({derived!r})"
                )
            attributes.append(f"id={_quoted(node.id)}")
        children = list(node.children or ())
        text_child: str | None = None
        # Its one child a text node: spelled on the line of its tags.
        if len(children) == 1 and self.is_implicit(children[0], node.id):
            text_child = self.text_node(children[0], inline=True)
        attributes += [self.attribute(node, prop) for prop in node.props or ()]
        head = f"<{node.component}{''.join(' ' + a for a in attributes)}"
        wrapped = len(pad) + len(head) > LINE_WIDTH and len(attributes) > 1
        if wrapped:
            head = (
                f"<{node.component}\n"
                + "\n".join(f"{pad}{' ' * self.indent}{a}" for a in attributes)
                + f"\n{pad}"
            )
        if text_child is not None:
            lines.append(f"{pad}{head}>{text_child}</{node.component}>")
            return
        if not children:
            lines.append(f"{pad}{head}/>" if wrapped else f"{pad}{head} />")
            return
        lines.append(f"{pad}{head}>")
        counts: dict[str, int] = {}
        implicit = 0
        for child in children:
            if self.is_implicit(child, node.id):
                if child.id != f"{node.id}/#{implicit}":
                    raise ValueError(
                        f"<{node.component}> ({node.id}): the text node {child.id!r} is out of order"
                    )
                implicit += 1
                lines.append(
                    f"{pad}{' ' * self.indent}{self.text_node(child, inline=False)}"
                )
                continue
            index = counts.get(child.component, 0)
            counts[child.component] = index + 1
            self.node(child, f"{node.id}/{child.component}[{index}]", depth + 1, lines)
        lines.append(f"{pad}</{node.component}>")

    @staticmethod
    def is_implicit(child: ComponentNodeInput, parent: str) -> bool:
        """Whether ``child`` is a run of text of ``parent``: a text node, or what one was stored as before."""
        match = _IMPLICIT.fullmatch(child.id)
        return (
            match is not None
            and match.group("parent") == parent
            and child.component in (TEXT_NODE, *LEGACY_IMPLICIT_TEXTS)
        )

    def text_node(self, child: ComponentNodeInput, *, inline: bool) -> str:
        """A text node as the text it was parsed from.

        Raises:
            ValueError: If it holds anything but its one value, or a value text cannot spell.
        """
        key = TEXT_VALUE if child.component == TEXT_NODE else "text"
        props = child.props or ()
        text = (
            self.text_of(props[0], child, inline=inline)
            if len(props) == 1 and props[0].key == key and not child.children
            else None
        )
        if text is None:
            raise ValueError(f"the text node {child.id!r} cannot be spelled as text")
        return text

    # -- text

    def text_of(
        self, prop: ComponentPropInput, node: ComponentNodeInput, *, inline: bool = True
    ) -> str | None:
        """``prop`` as text children, or None when only an attribute spells it.

        ``inline``: printed on the line of its tags, where JSX keeps the spaces at its ends;
        on a line of its own they are trimmed, so they are spelled as strings.
        """
        if prop.declares_value or prop.agent_call is not None:
            return None
        if isinstance(prop.static_value, str):
            return _text_literal(prop.static_value, edges=not inline)
        if prop.dynamic_value is not None:
            if (
                prop.dynamic_value.literal is not None
                or prop.dynamic_value.path is None
                or prop.static_value is not None
            ):
                return None
            return "{" + self.path(prop.dynamic_value.path) + "}"
        call = prop.util_call
        if call is not None and call.operation == TEMPLATE_FUNCTION:
            parts = _template_parts(call)
            if parts is None:
                return "{" + self.expression_of_call(call, 0) + "}"
            out: list[str] = []
            for index, part in enumerate(parts):
                edge = not inline and index in (0, len(parts) - 1)
                out.append(
                    _text_literal(part, edges=edge)
                    if isinstance(part, str)
                    else "{" + self.argument(part, 0) + "}"
                )
            return "".join(out)
        if call is not None:
            return "{" + self.expression_of_call(call, 0) + "}"
        if isinstance(prop.static_value, int | float) and not isinstance(
            prop.static_value, bool
        ):
            return "{" + _literal(prop.static_value) + "}"
        return None

    # -- attributes

    def attribute(self, node: ComponentNodeInput, prop: ComponentPropInput) -> str:
        key = prop.key
        if prop.agent_call is not None:
            into = f" into {prop.declares_value}" if prop.declares_value else ""
            return f"{key}={{{self.agent_call(prop.agent_call)}{into}}}"
        if prop.declares_value is not None:
            if (
                node.component == FOREACH
                and key in ("let", "index")
                and prop.static_value == prop.declares_value
            ):
                return f"{key}={_quoted(prop.declares_value)}"
            if (
                node.component in (LOCAL_COMPONENT, LET_COMPONENT)
                and key == NAME_PROP
                and prop.static_value == prop.declares_value
            ):
                return f"{key}={_quoted(prop.declares_value)}"
            raise ValueError(
                f"<{node.component}> ({node.id}): {key} declares {prop.declares_value!r}, which BSX cannot spell"
            )
        if prop.util_call is not None:
            call = prop.util_call
            sugar = (
                self.pick_sugar(call)
                or self.query_sugar(call)
                or self.local_sugar(call)
            )
            if sugar is not None:
                return f"{key}={{{sugar}}}"
            if (
                key == CLASS_NAME
                and call.operation == CLASSES_FUNCTION
                and call.arguments
                and len(call.arguments) == 1
            ):
                values = call.arguments[0]
                if values.key == "values" and (
                    values.value_list is not None or values.value_dict is not None
                ):
                    return f"{key}={{{self.argument(values, 0)}}}"
            return f"{key}={{{self.expression_of_call(call, 0)}}}"
        if prop.dynamic_value is not None:
            if (
                prop.dynamic_value.literal is not None
                or prop.dynamic_value.path is None
            ):
                raise ValueError(
                    f"<{node.component}> ({node.id}): {key} has a fallback literal, which BSX cannot spell"
                )
            return f"{key}={{{self.path(prop.dynamic_value.path)}}}"
        value = prop.static_value
        if value is True:
            return key
        if isinstance(value, str):
            if (
                self.custom
                and key == LIKE
                and node.component in (LOCAL_COMPONENT, DEPENDENCIES)
                and value.startswith("deps.")
            ):
                value = f"{AGENTS_ROOT}.{value.removeprefix('deps.')}"
            return f"{key}={_quoted(value)}"
        if isinstance(value, list | dict) and key == CLASS_NAME:
            raise ValueError(
                f"<{node.component}> ({node.id}): a static className list reads back as str.classes"
            )
        return f"{key}={{{_literal(value)}}}"

    # -- expressions

    def query_sugar(self, call: UtilCallInput) -> str | None:
        """``query.refetch`` / ``query.fetch_more`` as BSX writes them (``queries.<name>.refetch()``),
        or None when the call is not one the sugar spells (a query named by an expression)."""
        if call.operation not in (REFETCH_FUNCTION, FETCH_MORE_FUNCTION):
            return None
        arguments = call.arguments or ()
        if not arguments or arguments[0].key != "query":
            return None
        named = arguments[0]
        if not isinstance(named.value_literal, str) or not _IDENTIFIER.fullmatch(
            named.value_literal
        ):
            return None
        if any(
            value is not None
            for value in (
                named.value_path,
                named.util_call,
                named.agent_call,
                named.value_list,
                named.value_dict,
            )
        ):
            return None
        if call.operation == REFETCH_FUNCTION:
            return (
                f"queries.{named.value_literal}.refetch()"
                if len(arguments) == 1
                else None
            )
        variables: list[str] = []
        if len(arguments) > 2:
            return None
        if len(arguments) == 2:
            given = arguments[1]
            if given.key != "variables" or not given.value_dict:
                return None
            for variable in given.value_dict:
                if variable.key is None or not _IDENTIFIER.fullmatch(variable.key):
                    return None
                variables.append(f"{variable.key}: {self.argument(variable, 0)}")
        return f"queries.{named.value_literal}.fetch_more({', '.join(variables)})"

    def local_sugar(self, call: UtilCallInput) -> str | None:
        """``local.set`` / ``local.reset`` / ``local.toggle`` as BSX writes them (``x.set(v)``), or
        None when the call is not one the sugar spells."""
        verb = next(
            (verb for verb, name in LOCAL_SUGAR.items() if name == call.operation), None
        )
        arguments = call.arguments or ()
        if verb is None or not arguments or arguments[0].key != "local":
            return None
        target = arguments[0].value_literal
        if not isinstance(target, str) or any(
            value is not None
            for value in (
                arguments[0].value_path,
                arguments[0].util_call,
                arguments[0].agent_call,
                arguments[0].value_list,
                arguments[0].value_dict,
            )
        ):
            return None
        parts = target.split(".")
        if (
            not all(_IDENTIFIER.fullmatch(part) for part in parts)
            or parts[0] in self.vocabulary.reserved
            or parts[0] in self.vocabulary.function_namespaces
            or parts[0] in self.references
        ):
            return None
        if verb != "set":
            return f"{target}.{verb}()" if len(arguments) == 1 else None
        if len(arguments) != 2 or arguments[1].key != "value":
            return None
        return f"{target}.set({self.argument(arguments[1], 0)})"

    def path(self, path: str) -> str:
        """``path`` as BSX writes it: one through declared dependencies (stored
        ``deps.cells__microscope.stage``) reads ``cells.microscope.stage``."""
        parts = path.split(".")
        if len(parts) > 1 and parts[0] == "deps":
            key, separator, name = parts[1].partition(REFERENCE_SEPARATOR)
            if separator and key in self.references:
                return ".".join((key, name, *parts[2:]))
            if self.custom:
                return ".".join((AGENTS_ROOT, *parts[1:]))
        return path

    def pick_sugar(self, call: UtilCallInput) -> str | None:
        """``deps.pick`` as BSX writes it (``cells.pick(microscope: id)``), or None when
        the call is not one the sugar spells."""
        if call.operation != PICK_FUNCTION:
            return None
        arguments = call.arguments or ()
        if (
            len(arguments) != 2
            or arguments[0].key != "key"
            or arguments[1].key != "picks"
        ):
            return None
        key, picks = arguments[0].value_literal, arguments[1].value_dict
        if not isinstance(key, str) or key not in self.references or not picks:
            return None
        written: list[str] = []
        for pick in picks:
            if pick.key is None or not _IDENTIFIER.fullmatch(pick.key):
                return None
            written.append(f"{pick.key}: {self.argument(pick, 0)}")
        return f"{key}.{PICK_VERB}({', '.join(written)})"

    def agent_call(self, call: AgentProbeInput) -> str:
        callee = (
            f"self.{call.operation}"
            if call.dependency == "self"
            else self.path(f"deps.{call.dependency}.{call.operation}")
        )
        arguments: list[str] = []
        for argument in call.arguments or ():
            if argument.key is None or not _IDENTIFIER.fullmatch(argument.key):
                raise ValueError(
                    f"{callee}: a task call names its arguments, not {argument.key!r}"
                )
            arguments.append(f"{argument.key}: {self.argument(argument, 0)}")
        return f"{callee}({', '.join(arguments)})" + (
            f" with {call.given}" if call.given else ""
        )

    def expression_of_call(self, call: UtilCallInput, needed: int) -> str:
        text, precedence = self.call(call)
        return f"({text})" if precedence < needed else text

    def call(self, call: UtilCallInput) -> tuple[str, int]:
        arguments = {argument.key: argument for argument in call.arguments or ()}
        keys = [argument.key for argument in call.arguments or ()]
        operation = call.operation
        if operation in _ARITHMETIC and keys == ["a", "b"]:
            own, symbol = _ARITHMETIC[operation]
            # Left-associative: a right operand of the same level keeps its parentheses.
            return (
                f"{self.argument(arguments['a'], own)} {symbol} {self.argument(arguments['b'], own + 1)}",
                own,
            )
        if operation == "math.neg" and keys == ["a"]:
            operand = arguments["a"]
            # -5 reads back as the literal: a negated number keeps its parentheses.
            if isinstance(operand.value_literal, int | float) and not isinstance(
                operand.value_literal, bool
            ):
                return f"-({self.argument(operand, 0)})", _NOT
            return "-" + self.argument(operand, _NOT), _NOT
        if operation in _COMPARISONS and keys == ["a", "b"]:
            needed = _RELATION + 1 if operation in ("cmp.eq", "cmp.ne") else _ADDITIVE
            return (
                f"{self.argument(arguments['a'], needed)} {_COMPARISONS[operation]} {self.argument(arguments['b'], needed)}",
                (_EQUALITY if operation in ("cmp.eq", "cmp.ne") else _RELATION),
            )
        if operation in _LOGICAL and keys == ["values"]:
            values = arguments["values"].value_list
            if values is not None and len(values) >= 2:
                own, joiner = _LOGICAL[operation]
                return joiner.join(
                    self.argument(value, own + 1) for value in values
                ), own
        if operation == "logic.negate" and keys == ["a"]:
            return "!" + self.argument(arguments["a"], _NOT), _NOT
        if operation == "logic.choose" and keys == ["cond", "then", "otherwise"]:
            return (
                f"{self.argument(arguments['cond'], _COALESCE)} ? {self.argument(arguments['then'], 0)} : {self.argument(arguments['otherwise'], 0)}",
                _TERNARY,
            )
        function = self.view.functions.get(operation)
        printed: list[str] = []
        if function is None:
            positional = sorted(
                (
                    a
                    for a in call.arguments or ()
                    if a.key is not None and a.key.isdigit()
                ),
                key=lambda a: int(a.key or 0),
            )
            if [a.key for a in positional] != [
                str(index) for index in range(len(positional))
            ]:
                raise ValueError(
                    f"{operation}: its positional arguments are not numbered 0, 1, ..."
                )
            printed = [self.argument(a, 0) for a in positional]
            printed += [
                f"{a.key}: {self.argument(a, 0)}"
                for a in call.arguments or ()
                if a.key is not None and not a.key.isdigit()
            ]
            return f"{operation}({', '.join(printed)})", _ATOM
        params = list(function.keys)
        if params == ["values"] and keys == ["values"]:
            values = arguments["values"]
            if values.value_list is not None and len(values.value_list) >= 2:
                return (
                    f"{operation}({', '.join(self.argument(v, 0) for v in values.value_list)})",
                    _ATOM,
                )
            return f"{operation}({self.argument(values, 0)})", _ATOM
        if keys == params[: len(keys)]:
            printed = [self.argument(arguments[key], 0) for key in keys]
        else:
            printed = [
                f"{key}: {self.argument(arguments[key], 0)}"
                for key in keys
                if key is not None
            ]
        return f"{operation}({', '.join(printed)})", _ATOM

    def argument(self, argument: ActionArgumentInput, needed: int) -> str:
        if argument.agent_call is not None:
            raise ValueError("a task call is a callback's one thing, never an argument")
        if argument.value_path is not None:
            return self.path(argument.value_path)
        if argument.util_call is not None:
            return self.expression_of_call(argument.util_call, needed)
        if argument.value_list is not None:
            return (
                "["
                + ", ".join(self.argument(item, 0) for item in argument.value_list)
                + "]"
            )
        if argument.value_dict is not None:
            entries: list[str] = []
            for entry in argument.value_dict:
                if not entry.key:
                    raise ValueError("an object's key is a non-empty string")
                name = (
                    entry.key
                    if _IDENTIFIER.fullmatch(entry.key)
                    else json.dumps(entry.key, ensure_ascii=False)
                )
                entries.append(f"{name}: {self.argument(entry, 0)}")
            return "{" + ", ".join(entries) + "}"
        return _literal(argument.value_literal)


def _template_parts(call: UtilCallInput) -> list[str | ActionArgumentInput] | None:
    """The parts a ``str.template`` call was parsed from, or None when no text spells it."""
    arguments = {argument.key: argument for argument in call.arguments or ()}
    template = arguments.get("template")
    values = arguments.get("values")
    if (
        template is None
        or not isinstance(template.value_literal, str)
        or values is None
        or values.value_list is None
    ):
        return None
    items = list(values.value_list)
    parts: list[str | ActionArgumentInput] = []
    literal: list[str] = []
    expected = 0
    position = 0
    text = template.value_literal
    for match in _PLACEHOLDER.finditer(text):
        literal.append(text[position : match.start()])
        position = match.end()
        token = match.group(0)
        if token in ("{{", "}}"):
            literal.append(token[0])
            continue
        if (
            match.group(1) is None
            or int(match.group(1)) != expected
            or expected >= len(items)
        ):
            return None
        if "".join(literal):
            parts.append("".join(literal))
        literal = []
        parts.append(items[expected])
        expected += 1
    literal.append(text[position:])
    if "".join(literal):
        parts.append("".join(literal))
    if expected != len(items):
        return None
    return parts


def _text_literal(text: str, *, edges: bool) -> str:
    """A literal run of text: raw when the parser reads it back unchanged, a string expression
    otherwise; with ``edges``, spaces at its ends would be trimmed too."""
    unsafe = (
        not text
        or (edges and text != text.strip(" "))
        or "  " in text
        or any(char in text for char in "\n\r\t{}<>")
    )
    if unsafe:
        return "{" + json.dumps(text, ensure_ascii=False) + "}"
    return text.replace("&", "&amp;")


def _quoted(value: str) -> str:
    """An attribute string, in the quotes that need no escaping when there are such."""
    escaped = value.replace("&", "&amp;").replace("<", "&lt;")
    if '"' in escaped and "'" not in escaped:
        return f"'{escaped}'"
    return '"' + escaped.replace('"', "&quot;") + '"'


def _literal(value: JSON) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int | float):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"{value!r} is not a JSON number")
        return json.dumps(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ", ".join(_literal(item) for item in value) + "]"
    entries = [
        f"{key if _IDENTIFIER.fullmatch(key) else json.dumps(key, ensure_ascii=False)}: {_literal(item)}"
        for key, item in value.items()
    ]
    if any(not key for key in value):
        raise ValueError("an object's key is a non-empty string")
    return "{" + ", ".join(entries) + "}"


def to_bsx(
    node: ComponentNodeInput, *, view: BlokView | None = None, indent: int = 2
) -> str:
    """Print ``node`` as v2 BSX that :func:`parse_bsx` (with the same view) reads back into it.

    Raises:
        ValueError: If the tree holds something BSX cannot spell (an id that is neither
            explicit nor derived, a fallback literal, a declared value other than a let or an
            into, implicit Text where the parser would not make it).
    """
    lines: list[str] = []
    printer = _Printer(view or default_view(), indent)
    printer.references = frozenset(
        declared.key for declared in declared_dependencies(node)
    )
    printer.custom = node.component == BLOK and any(
        prop.key == "kind" and prop.static_value == "custom"
        for prop in node.props or ()
    )
    printer.node(node, f"{node.component}[0]", 0, lines)
    return "\n".join(lines)


def to_bsx_all(
    nodes: Sequence[ComponentNodeInput], *, view: BlokView | None = None
) -> list[str]:
    """Every root of a blok, printed."""
    return [to_bsx(node, view=view) for node in nodes]


__all__ = ["LINE_WIDTH", "to_bsx", "to_bsx_all"]
