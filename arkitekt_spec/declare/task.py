"""The injectable task: what an action writes as ``task: Task``.

:class:`Task` is everything an action may do with the task it runs as: know who it
runs for, report logs and progress, stop at pause points, and call other actions as
its children. The declaration only needs to recognise the parameter (it is injected,
not a port); the runtime that executes the action hands in its own implementation,
which sets :data:`TASK_MARKER` on its class.

An action called directly, with no runtime behind it, takes :meth:`Task.local`: a
:class:`LocalTask` that logs, never pauses, and refuses calls with
:class:`~arkitekt_spec.declare.agents.errors.NoCallerError`.
"""

import asyncio
import contextlib
import inspect
import logging
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Generator
from dataclasses import dataclass
from enum import Enum
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Literal,
    Protocol,
    TypeVar,
    runtime_checkable,
)

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from arkitekt_spec.actions import (
    AgentDependencyInput,
    BlokDemoInput,
    DescriptorOperator,
    ReturnPortInput,
)
from arkitekt_spec.declare.agents.errors import NoCallerError
from arkitekt_spec.declare.errors import AgentLost, DismissedError
from arkitekt_spec.declare.live import Live, LocalLive
from arkitekt_spec.declare.targets import CallTarget, ImplementationTarget
from arkitekt_spec.scalars import ActionHash

logger = logging.getLogger("arkitekt.task")

T = TypeVar("T")

TASK_MARKER = "__arkitekt_task__"
"""The class attribute that makes a parameter receive the running task."""


@dataclass(frozen=True)
class StateRef:
    """A dependency's state, named by the workflow (``handler.plate`` on a dependency proxy).

    What ``task.guard`` watches: it names the state, it does not hold its value.
    """

    dependency: str
    """The dependency's key: the workflow's parameter."""
    state: str
    """The state's attribute on the dependency's protocol."""


class LogLevel(str, Enum):
    """How loud a task's log line is."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    ERROR = "ERROR"
    WARN = "WARN"
    CRITICAL = "CRITICAL"


class HookKind(str, Enum):
    """When a server-side hook runs, relative to the task it is attached to."""

    CLEANUP = "CLEANUP"
    INIT = "INIT"
    __str__ = str.__str__


class HookInput(BaseModel):
    """An action the server runs at a lifecycle point of a task (its ``kind``)."""

    kind: HookKind = Field(description="When the hook runs.")
    hash: ActionHash = Field(description="The hash of the action that is the hook.")
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True, use_enum_values=True
    )


class AssignPrompt(BaseModel):
    """Why a task wants something a person has to approve: a child call, or a hold.

    It is the agent's own words. Whoever shows it shows what the server knows next to
    it (the action, the agent, the arguments), so it explains and never decides.
    """

    title: str = Field(description="One line: what the task wants to do.")
    description: str | None = Field(default=None, description="A few sentences on why.")
    model_config = ConfigDict(frozen=True, extra="forbid")


class StateRequirement(BaseModel):
    """What the called agent's state must hold for a call to run.

    The agent tests it after taking the action's locks and the locks the named state
    requires, before any of the action runs; on a mismatch the call raises
    :class:`~arkitekt_spec.declare.errors.StatePreconditionFailed`. A state that declares
    no ``required_locks`` is guarded by nothing, so for it the test is a snapshot: the
    state may still change while the action runs. Locks keep other *actions* out; a
    manager or background hook reporting into the state may still change it.

    ``path`` is an RFC 6901 pointer into the state's value (``/busy``,
    ``/stage/position/0``). A path the state does not hold fails, except for
    ``EXISTS`` with ``value=False``, which asks for absence.
    """

    state: str = Field(
        description="The state's interface on the agent (`@app.state(name=...)`)."
    )
    path: str = Field(
        pattern=r"^/",
        description="An RFC 6901 pointer into the state's value, e.g. '/busy' or '/stage/position/0'.",
    )
    operator: DescriptorOperator = Field(
        description="How the value at `path` is compared with `value`."
    )
    value: Any | None = Field(
        default=None,
        description="What the value is compared with: IN/NOT_IN take a list, LTE/GTE a number, EXISTS true or false.",
    )
    model_config = ConfigDict(frozen=True, extra="forbid", use_enum_values=True)


class Decision(BaseModel):
    """What came back from a hold (:meth:`Task.ahold`), or an ask before it is unpacked.

    ``approved`` is False when the person said no; the task goes on and decides what
    that means. ``auto`` is True when nobody was asked: the run is in auto-mode (or
    the task is local). ``values`` is what the person answered through an ask's blok,
    keyed by its returns and checked against them by the server; a structure comes as
    ``{"__identifier", "object"}``.
    """

    approved: bool
    answer: str | None = None
    auto: bool = False
    values: dict[str, Any] | None = None
    model_config = ConfigDict(frozen=True, extra="forbid")


class TaskBlok(BaseModel):
    """A blok a task shows a person: to ask (answered through it) or to inform (shown
    while the task goes on).

    Exactly one of ``key``, ``id`` (any blok of the organization) or ``source`` (v2 BSX the
    server parses into a blok made for this task alone) names it. ``key`` names one of the
    asks or informs the running action declared (``<parameter>.<method>``: what an
    interactions protocol's proxy sends). One by ``id`` or ``source`` is dynamic
    (:meth:`Task.adynamic_ask`, :meth:`Task.adynamic_inform`). A ``source`` blok reads the sending task as ``task`` (``task.status``,
    ``task.ask``, once answered ``task.answer.<key>``), what it is opened on as ``args.<key>``,
    the sending agent as ``self`` and the task's dependencies as ``deps.<key>``; it answers
    with ``task.answer(values: {key: value, ...})``, keyed by ``returns``.
    """

    key: str | None = Field(
        default=None,
        description="One of the asks or informs the running action declared (`<parameter>.<method>`).",
    )
    id: str | None = Field(
        default=None, description="Any blok of the organization, by its id."
    )
    source: str | None = Field(
        default=None, description="The blok as v2 BSX, made for this task alone."
    )
    name: str | None = Field(
        default=None,
        description="A title for whoever sees it; the blok's own name when left out.",
    )
    args: dict[str, JsonValue] | None = Field(
        default=None, description="What it is opened on, read under `args.<key>`."
    )
    returns: list[ReturnPortInput] | None = Field(
        default=None,
        description="What an answer holds, as return ports (`{key, kind, identifier?, nullable?, children?}`). A `source` blok declares them here; a named one has its own.",
    )
    dependencies: list[AgentDependencyInput] | None = Field(
        default=None, description="A `source` blok's agent dependencies besides `self`."
    )
    agent_mappings: dict[str, str] | None = Field(
        default=None,
        description="Dependency key to agent id. A dependency left out that the sending agent satisfies is bound to it.",
    )
    vocab: Literal[2] | None = Field(
        default=None,
        description="The blok language version a `source` blok is written in; 2, the only one, when left out.",
    )
    catalog: str | None = Field(
        default=None,
        description="The catalog a `source` blok is written for (its address, or the name of one registered in the organization); the base catalog when left out.",
    )
    demo: BlokDemoInput | None = Field(
        default=None, description="What a preview renders a `source` blok with."
    )
    model_config = ConfigDict(frozen=True, extra="forbid")

    @model_validator(mode="after")
    def _named_once(self) -> "TaskBlok":
        named = [
            field
            for field in ("key", "id", "source")
            if getattr(self, field) is not None
        ]
        if len(named) != 1:
            raise ValueError(
                f"A task's blok is named by exactly one of key, id or source, not {named or 'none'}"
            )
        return self


def as_task_blok(
    blok: "TaskBlok | str",
    *,
    args: dict[str, JsonValue] | None = None,
    returns: list[ReturnPortInput] | None = None,
    name: str | None = None,
) -> TaskBlok:
    """``blok`` as a :class:`TaskBlok`: a string is BSX source; ``args``, ``returns`` and
    ``name`` fill what it leaves out."""
    if isinstance(blok, str):
        return TaskBlok(source=blok, args=args, returns=returns, name=name)
    extra = {
        k: v
        for k, v in {"args": args, "returns": returns, "name": name}.items()
        if v is not None
    }
    return blok.model_copy(update=extra) if extra else blok


@dataclass
class AssignmentHook:
    """Code a task runs when its assignment receives a message of ``kind``.

    ``kind`` is ``"pause"`` or ``"unpause"``; ``hook`` is awaited with the message
    (e.g. to stop a device when the user pauses the task).
    """

    id: str
    kind: str
    hook: Callable[[Any], Awaitable[None]]


@runtime_checkable
class Task(Protocol):
    """The task an action runs as: who it is for, what it reports, what it calls."""

    __arkitekt_task__: ClassVar[bool] = True

    @property
    def id(self) -> str:
        """The task's id."""
        ...

    @property
    def user(self) -> str:
        """The user the task runs for."""
        ...

    @property
    def assigner(self) -> str:
        """The user who assigned the task: the human at the root of its tree, the same for
        every task it delegated to (where :attr:`user` is whoever caused this hop)."""
        ...

    @property
    def org(self) -> str:
        """The organization the task runs in, ``"<iss>#<org>"``."""
        ...

    @property
    def token(self) -> str | None:
        """The task's provenance token, if it has one."""
        ...

    # -- reporting -------------------------------------------------------- #

    def log(self, message: str, level: LogLevel = ...) -> None:
        """Log ``message`` under this task."""
        ...

    async def alog(self, message: str, level: LogLevel = ...) -> None:
        """Log ``message`` under this task."""
        ...

    def progress(self, percentage: int, message: str | None = None) -> None:
        """Report how far the task is, in percent."""
        ...

    async def aprogress(self, percentage: int, message: str | None = None) -> None:
        """Report how far the task is, in percent."""
        ...

    def pausepoint(self) -> None:
        """Pause here if the task was asked to."""
        ...

    async def apausepoint(self) -> None:
        """Pause here if the task was asked to."""
        ...

    def check_cancelled(self) -> None:
        """Stop here if the task was cancelled.

        A function that is not ``async`` only learns of a cancellation where it
        asks: here, and at :meth:`progress` and :meth:`log`. Call it between the
        steps of anything long -- before each move, each frame, each file -- so
        a cancelled task stops instead of running to its end.
        """
        ...

    def install_hook(self, hook: AssignmentHook) -> None:
        """Run ``hook`` when the task's assignment receives a message of its kind."""
        ...

    # -- effects ---------------------------------------------------------- #
    # A value the task takes from outside itself. The running task records each
    # one (an ``EFFECT`` in its history) so that a replay can return the same
    # value instead of taking a new one.

    def now(self) -> float:
        """The current time, in epoch seconds, recorded as the task's effect."""
        ...

    async def anow(self) -> float:
        """The current time, in epoch seconds, recorded as the task's effect."""
        ...

    def random(self, n: int = 16) -> str:
        """``n`` random bytes, as hex, recorded as the task's effect."""
        ...

    async def arandom(self, n: int = 16) -> str:
        """``n`` random bytes, as hex, recorded as the task's effect."""
        ...

    def sleep(self, seconds: float) -> None:
        """Sleep for ``seconds``: the deadline is recorded, then slept until."""
        ...

    async def asleep(self, seconds: float) -> None:
        """Sleep for ``seconds``: the deadline is recorded, then slept until."""
        ...

    def record(self, fn: Callable[[], T], key: str | None = None) -> T:
        """Take a value from outside the task through ``fn``, recorded so a resumed
        workflow gets the same one back instead of calling ``fn`` again. JSON only."""
        ...

    async def arecord(
        self, fn: Callable[[], T | Awaitable[T]], key: str | None = None
    ) -> T:
        """Take a value from outside the task through ``fn`` (awaited if it is a
        coroutine function), recorded so a resumed workflow gets the same one back."""
        ...

    # -- deciding about a lost step ---------------------------------------- #

    def retry(
        self,
        call: Callable[..., T],
        *args: Any,
        attempts: int = 3,
        if_started: bool = False,
        **kwargs: Any,
    ) -> T:
        """Call ``call(*args, **kwargs)``, again when its agent is lost (``AgentLost``).

        Only when that is safe: when the lost step never started, or when you say so with
        ``if_started=True``. Anything else is re-raised: that decision is yours.
        """
        ...

    async def aretry(
        self,
        call: Callable[..., T | Awaitable[T]],
        *args: Any,
        attempts: int = 3,
        if_started: bool = False,
        **kwargs: Any,
    ) -> T:
        """:meth:`retry`, awaiting ``call``."""
        ...

    def guard(
        self, state: object, *paths: str
    ) -> "contextlib.AbstractContextManager[None]":
        """Watch a dependency's state (the ``paths`` of it, or all of it) across a resume.

        ``state`` is the state attribute of a dependency (``handler.plate``): the protocol
        types it as the state's class, and the proxy hands over a :class:`StateRef`.

        On a resumed run, entering the guard raises ``StateChanged`` if anything other than
        this workflow's own calls changed it since the first run entered, or its agent
        restarted and set it up again.
        """
        ...

    def aguard(
        self, state: object, *paths: str
    ) -> "contextlib.AbstractAsyncContextManager[None]":
        """:meth:`guard`, entered with ``async with``."""
        ...

    def qualified(self, *qualifiers: str) -> "contextlib.AbstractContextManager[None]":
        """Say what the state changes made in the block are for.

        Every patch the task writes inside carries ``qualifiers`` (added to those of an
        enclosing block), so whoever follows the state can tell a homing move from a
        measurement. The names are the app's own::

            with task.qualified("homing"):
                state.position = 0
        """
        ...

    def updating(self, *states: object) -> "contextlib.AbstractContextManager[None]":
        """Make everything the block changes on a state one update of it.

        A state changes by updates: each takes it from one revision to the next, and
        whoever follows the state sees an update whole or not at all. One assignment is
        one update. To change several things as one::

            with task.updating(stage):
                stage.x = 10
                stage.y = 20
                stage.moving = False

        Nobody is ever shown the stage at the new ``x`` and the old ``y``. Each state named
        gets one update of its own. The block is for a short, synchronous stretch: the
        state is held for it, so another task changing the same state waits until it is
        left, and nothing in it should wait for anything else. If the block raises, what
        it had changed until then is still one update.
        """
        ...

    def collect(self, *values: object) -> None:
        """Let go of memory structures this workflow's calls returned, before it ends::

            frame = microscope.capture()
            count = counter.count_cells(frame)
            task.collect(frame)

        What is made in a workflow lives until it ends. One it collects is dropped at once
        by the agent that keeps it: collect it when no call needs it any more.
        """
        ...

    async def acollect(self, *values: object) -> None:
        """:meth:`collect`, awaited."""
        ...

    def hold(
        self,
        message: str,
        *,
        prompt: AssignPrompt | None = None,
        lost: AgentLost | None = None,
    ) -> Decision:
        """Wait for a person to decide: the task is HELD with ``message`` (and ``prompt``)
        until someone approves or denies it, and returns their :class:`Decision`.

        A denial does not end the task: ``approved`` is False and the task goes on. A
        cancel still ends it. In a run in auto-mode the server approves at once, with
        ``auto`` set. ``lost`` puts what is known about a lost step (its effects, last
        progress) in front of whoever decides. A resumed workflow gets the decision it
        already had back, without holding again.
        """
        ...

    async def ahold(
        self,
        message: str,
        *,
        prompt: AssignPrompt | None = None,
        lost: AgentLost | None = None,
    ) -> Decision:
        """:meth:`hold`, awaited."""
        ...

    def dynamic_ask(
        self,
        blok: "TaskBlok | str",
        *,
        args: dict[str, JsonValue] | None = None,
        returns: list[ReturnPortInput] | None = None,
    ) -> dict[str, Any]:
        """Ask a person through a blok made now: the task is HELD on ``blok`` (a
        :class:`TaskBlok`, or BSX source) until they answer in it.

        Only an action declaring ``dynamic_asks`` may; one asking what it knows up front
        declares an interactions protocol instead (:mod:`arkitekt_spec.declare.interactions`), typed. The
        blok is the prompt: its ``name`` is what the ask is listed as. Returns what the blok
        answered (``task.answer(values: {...})``), checked by the server against its
        ``returns``; a structure comes as ``{"__identifier", "object"}``. Raises
        :class:`~arkitekt_spec.declare.errors.DismissedError` when it is dismissed, and
        :class:`~arkitekt_spec.declare.errors.BlokRefused` when the server cannot make the
        blok or refuses the ask. A resumed workflow gets the answer it already had back.
        """
        ...

    async def adynamic_ask(
        self,
        blok: "TaskBlok | str",
        *,
        args: dict[str, JsonValue] | None = None,
        returns: list[ReturnPortInput] | None = None,
    ) -> dict[str, Any]:
        """:meth:`dynamic_ask`, awaited."""
        ...

    def dynamic_inform(
        self, blok: "TaskBlok | str", *, args: dict[str, JsonValue] | None = None
    ) -> None:
        """Show a person a blok made now (a :class:`TaskBlok`, or BSX source) while the task
        goes on: a chart of its progress, a result. Nothing waits.

        Only an action declaring ``dynamic_informs`` may; one showing what it knows up front
        declares an interactions protocol instead (:mod:`arkitekt_spec.declare.interactions`),
        typed. The blok's ``name`` is what the inform is listed as. A blok the server cannot
        make is logged by the agent, never raised here."""
        ...

    async def adynamic_inform(
        self, blok: "TaskBlok | str", *, args: dict[str, JsonValue] | None = None
    ) -> None:
        """:meth:`dynamic_inform`, awaited."""
        ...

    def dynamic_live(
        self, blok: "TaskBlok | str", *, args: dict[str, JsonValue] | None = None
    ) -> Live:
        """Show a person a blok made now for a ``with`` (or ``async with``) block that changes it::

            async with task.dynamic_live(source, args={"done": 0}) as live:
                await live.aupdate(done=3)    # the same tree, other args
                await live.aredraw(better)    # another tree

        Only an action declaring ``dynamic_informs`` may, as for :meth:`dynamic_inform`. Args
        are JSON: nothing declares them, so nothing converts them."""
        ...

    # -- calling ---------------------------------------------------------- #

    def call(
        self,
        target: CallTarget | ImplementationTarget,
        *args: Any,  # the action's own arguments
        **kwargs: Any,  # ditto, by keyword
    ) -> object:  # whatever the action returns
        """Call an action as a child of this task and wait for its result::

            task.call(action, x=21)

        Takes the options of :meth:`acall` as keywords.

        Raises:
            NoCallerError: If nothing routes this task's calls (a local task, a
                served app).
        """
        ...

    async def acall(
        self,
        target: CallTarget | ImplementationTarget,
        *args: Any,  # the action's own arguments
        reference: str | None = None,
        hooks: list[HookInput] | None = None,
        capture: bool = False,
        ephemeral: bool = False,
        escalate_to_interrupt: bool = False,
        cancel_timeout: float | None = None,
        prompt: AssignPrompt | None = None,
        state_requires: list[StateRequirement] | None = None,
        **kwargs: Any,  # ditto, by keyword
    ) -> object:  # whatever the action returns
        """Call an action as a child of this task::

            action = await rekuest.aresolve(action_id)  # rekuest: Rekuest, a parameter
            await task.acall(action, x=21)

        For an action found at run time, in a workflow with ``dynamic_calls=True``. An action
        you know beforehand is better declared as a dependency. Unless the run is in
        auto-mode, a person approves the call before it runs.

        Args:
            target: A fetched action or implementation. A task cannot look one up by id.
            *args: The action's arguments, in the order it declares them.
            reference: Your own name for this call. The same call under the same name finds
                the first task instead of starting another. Made up when left out.
            hooks: Actions the server starts along with the task.
            capture: Put what the action prints into the task's log. Its agent starts no
                other task meanwhile.
            ephemeral: For previews: the server drops the child, and what it called, a while
                after the run ended (a day by default). A structure it returned keeps its
                record, other data it made does not.
            escalate_to_interrupt: When cancelled, interrupt the child if it has not ended
                within ``cancel_timeout``.
            cancel_timeout: Seconds a cancelled call waits for its child to end (5 by default).
            prompt: Why, in your words, for the person who approves the call.
            state_requires: What the child's agent's state must hold for it to run.
            **kwargs: The action's arguments, by name.

        Raises:
            NoCallerError: If nothing routes this task's calls.
            DeniedError: If a person refused to let the child run.
            StatePreconditionFailed: If the child's agent's state did not match
                ``state_requires``; nothing of it ran.
        """
        ...

    def iterate(
        self,
        target: CallTarget | ImplementationTarget,
        *args: Any,  # the action's own arguments
        **kwargs: Any,  # ditto, by keyword
    ) -> Generator[object, None, None]:
        """Stream a generator action's yields as a child of this task, blocking between them.

        Raises:
            NoCallerError: If nothing routes this task's calls.
        """
        ...

    def aiterate(
        self,
        target: CallTarget | ImplementationTarget,
        *args: Any,  # the action's own arguments
        reference: str | None = None,
        hooks: list[HookInput] | None = None,
        capture: bool = False,
        ephemeral: bool = False,
        escalate_to_interrupt: bool = False,
        cancel_timeout: float | None = None,
        prompt: AssignPrompt | None = None,
        state_requires: list[StateRequirement] | None = None,
        **kwargs: Any,  # ditto, by keyword
    ) -> AsyncIterator[object]:
        """Stream a generator action's yields as a child of this task.

        Raises:
            NoCallerError: If nothing routes this task's calls.
        """
        ...

    async def acall_raw(
        self,
        kwargs: dict[str, JsonValue] | None = None,
        *,
        action: CallTarget | None = None,
        implementation: ImplementationTarget | None = None,
        reference: str | None = None,
        hooks: list[HookInput] | None = None,
        capture: bool = False,
        ephemeral: bool = False,
        escalate_to_interrupt: bool = False,
        cancel_timeout: float | None = None,
        prompt: AssignPrompt | None = None,
        state_requires: list[StateRequirement] | None = None,
    ) -> object:  # the backend's raw payload
        """Call with already-serialized arguments, as a child of this task.

        Nothing is shrunk or expanded: ``kwargs`` goes out as it is, and what comes
        back is the backend's payload.

        Raises:
            NoCallerError: If nothing routes this task's calls.
        """
        ...

    def aiterate_raw(
        self,
        kwargs: dict[str, JsonValue] | None = None,
        *,
        action: CallTarget | None = None,
        implementation: ImplementationTarget | None = None,
        reference: str | None = None,
        hooks: list[HookInput] | None = None,
        capture: bool = False,
        ephemeral: bool = False,
        escalate_to_interrupt: bool = False,
        cancel_timeout: float | None = None,
        prompt: AssignPrompt | None = None,
        state_requires: list[StateRequirement] | None = None,
    ) -> AsyncIterator[object]:
        """Stream with already-serialized arguments, as a child of this task.

        Raises:
            NoCallerError: If nothing routes this task's calls.
        """
        ...

    @classmethod
    def local(
        cls, id: str = "local", user: str = "local", org: str = "local"
    ) -> "Task":
        """A task for calling an action directly, with no runtime behind it.

        ``segment(image, task=Task.local(), mikro=mikro)``: logs and progress go to the
        ``arkitekt.task`` logger, pause points return at once, and calls raise
        :class:`~arkitekt_spec.declare.agents.errors.NoCallerError`.
        """
        return LocalTask(id=id, user=user, org=org)


def _no_caller(task_id: str) -> NoCallerError:
    return NoCallerError(
        f"Task {task_id!r} is local: it runs for no agent, so a call made through it has "
        "nothing to route it and nothing to be a child of. Run the app (arkitekt.run) to "
        "call as a child, or call through a client -- rekuest.call(action, ...) -- which "
        "makes a root."
    )


class LocalTask:
    """The task of an action called directly: it logs, never pauses, and cannot call."""

    __arkitekt_task__: ClassVar[bool] = True

    token: str | None = None

    def __init__(
        self,
        id: str = "local",
        user: str = "local",
        org: str = "local",
        assigner: str | None = None,
    ) -> None:
        """Make a local task, tagged ``id`` in its logs; ``assigner`` is ``user`` unless given."""
        self.id = id
        self.user = user
        self.assigner = assigner if assigner is not None else user
        self.org = org
        self.hooks: list[AssignmentHook] = []

    @classmethod
    def local(
        cls, id: str = "local", user: str = "local", org: str = "local"
    ) -> "LocalTask":
        """Another local task (every task type answers ``local()``)."""
        return cls(id=id, user=user, org=org)

    def log(self, message: str, level: LogLevel = LogLevel.INFO) -> None:
        """Log ``message`` under this task."""
        logger.log(_level(level), "[%s] %s", self.id, message)

    async def alog(self, message: str, level: LogLevel = LogLevel.INFO) -> None:
        """Log ``message`` under this task."""
        self.log(message, level)

    def progress(self, percentage: int, message: str | None = None) -> None:
        """Report progress, as a log line."""
        logger.info("[%s] %s%% %s", self.id, int(percentage), message or "")

    async def aprogress(self, percentage: int, message: str | None = None) -> None:
        """Report progress, as a log line."""
        self.progress(percentage, message)

    def pausepoint(self) -> None:
        """Nothing pauses a local call."""
        return

    async def apausepoint(self) -> None:
        """Nothing pauses a local call."""
        return

    def check_cancelled(self) -> None:
        """Nothing cancels a local call."""
        return

    def install_hook(self, hook: AssignmentHook) -> None:
        """Keep the hook; nothing pauses a local task, so it never runs."""
        self.hooks.append(hook)

    def now(self) -> float:
        """The current time; nothing records it."""
        return time.time()

    async def anow(self) -> float:
        """The current time; nothing records it."""
        return self.now()

    def random(self, n: int = 16) -> str:
        """``n`` random bytes, as hex; nothing records them."""
        return secrets.token_hex(n)

    async def arandom(self, n: int = 16) -> str:
        """``n`` random bytes, as hex; nothing records them."""
        return self.random(n)

    def sleep(self, seconds: float) -> None:
        """Sleep for ``seconds``."""
        time.sleep(max(0.0, seconds))

    async def asleep(self, seconds: float) -> None:
        """Sleep for ``seconds``."""
        await asyncio.sleep(max(0.0, seconds))

    def record(self, fn: Callable[[], T], key: str | None = None) -> T:
        """``fn()``; nothing records it."""
        return fn()

    async def arecord(
        self, fn: Callable[[], T | Awaitable[T]], key: str | None = None
    ) -> T:
        """``fn()``, awaited if it is a coroutine function; nothing records it."""
        value = fn()
        if inspect.isawaitable(value):
            return await value
        return value

    def retry(
        self,
        call: Callable[..., T],
        *args: Any,
        attempts: int = 3,
        if_started: bool = False,
        **kwargs: Any,
    ) -> T:
        """Call it, again when its agent is lost and that is safe (see :meth:`Task.retry`)."""
        return retry(call, *args, attempts=attempts, if_started=if_started, **kwargs)

    async def aretry(
        self,
        call: Callable[..., T | Awaitable[T]],
        *args: Any,
        attempts: int = 3,
        if_started: bool = False,
        **kwargs: Any,
    ) -> T:
        """Await it, again when its agent is lost and that is safe (see :meth:`Task.retry`)."""
        return await aretry(
            call, *args, attempts=attempts, if_started=if_started, **kwargs
        )

    @contextlib.contextmanager
    def guard(self, state: object, *paths: str) -> Generator[None, None, None]:
        """A local task is never resumed: nothing to watch."""
        yield

    @contextlib.asynccontextmanager
    async def aguard(self, state: object, *paths: str) -> AsyncIterator[None]:
        """A local task is never resumed: nothing to watch."""
        yield

    @contextlib.contextmanager
    def qualified(self, *qualifiers: str) -> Generator[None, None, None]:
        """A local task's changes go to no agent: there is no patch to qualify."""
        yield

    @contextlib.contextmanager
    def updating(self, *states: object) -> Generator[None, None, None]:
        """A local task's changes go to no agent: there is no update to make of them."""
        yield

    def collect(self, *values: object) -> None:
        """A local task's calls return the values themselves: Python lets go of them."""

    async def acollect(self, *values: object) -> None:
        """A local task's calls return the values themselves: Python lets go of them."""

    def hold(
        self,
        message: str,
        *,
        prompt: AssignPrompt | None = None,
        lost: AgentLost | None = None,
    ) -> Decision:
        """Nobody decides for a local task: it logs ``message`` and carries on, approved."""
        logger.log(
            logging.WARNING, "hold (a local task carries on, approved): %s", message
        )
        return Decision(approved=True, auto=True)

    async def ahold(
        self,
        message: str,
        *,
        prompt: AssignPrompt | None = None,
        lost: AgentLost | None = None,
    ) -> Decision:
        """Nobody decides for a local task: it logs ``message`` and carries on, approved."""
        return self.hold(message, prompt=prompt, lost=lost)

    def dynamic_ask(
        self,
        blok: "TaskBlok | str",
        *,
        args: dict[str, JsonValue] | None = None,
        returns: list[ReturnPortInput] | None = None,
    ) -> dict[str, Any]:
        """Nobody answers a local task: it logs the ask and raises
        :class:`~arkitekt_spec.declare.errors.DismissedError` (an ask has no answer to make up)."""
        task_blok = as_task_blok(blok, args=args, returns=returns)
        logger.log(
            logging.WARNING,
            "ask (nobody answers a local task): %s",
            task_blok.name or "a blok",
        )
        raise DismissedError("nobody answers a local task")

    async def adynamic_ask(
        self,
        blok: "TaskBlok | str",
        *,
        args: dict[str, JsonValue] | None = None,
        returns: list[ReturnPortInput] | None = None,
    ) -> dict[str, Any]:
        """Nobody answers a local task (see :meth:`dynamic_ask`)."""
        return self.dynamic_ask(blok, args=args, returns=returns)

    def dynamic_inform(
        self, blok: "TaskBlok | str", *, args: dict[str, JsonValue] | None = None
    ) -> None:
        """Nobody sees a local task's blok: it logs its name."""
        task_blok = as_task_blok(blok, args=args)
        logger.log(
            logging.INFO,
            "inform (nobody sees a local task's blok): %s",
            task_blok.name or "a blok",
        )

    async def adynamic_inform(
        self, blok: "TaskBlok | str", *, args: dict[str, JsonValue] | None = None
    ) -> None:
        """Nobody sees a local task's blok (see :meth:`dynamic_inform`)."""
        self.dynamic_inform(blok, args=args)

    def dynamic_live(
        self, blok: "TaskBlok | str", *, args: dict[str, JsonValue] | None = None
    ) -> Live:
        """Nobody sees a local task's blok: it logs its name."""
        return LocalLive(as_task_blok(blok, args=args).name or "a blok")

    def call(
        self,
        target: CallTarget | ImplementationTarget,
        *args: Any,
        **kwargs: Any,
    ) -> object:
        """Refuse: a local task cannot call.

        Raises:
            NoCallerError: Always.
        """
        raise _no_caller(self.id)

    async def acall(
        self,
        target: CallTarget | ImplementationTarget,
        *args: Any,
        reference: str | None = None,
        hooks: list[HookInput] | None = None,
        capture: bool = False,
        ephemeral: bool = False,
        escalate_to_interrupt: bool = False,
        cancel_timeout: float | None = None,
        prompt: AssignPrompt | None = None,
        state_requires: list[StateRequirement] | None = None,
        **kwargs: Any,
    ) -> object:
        """Refuse: a local task cannot call.

        Raises:
            NoCallerError: Always.
        """
        raise _no_caller(self.id)

    def iterate(
        self,
        target: CallTarget | ImplementationTarget,
        *args: Any,
        **kwargs: Any,
    ) -> Generator[object, None, None]:
        """Refuse: a local task cannot call.

        Raises:
            NoCallerError: Always.
        """
        raise _no_caller(self.id)

    async def aiterate(
        self,
        target: CallTarget | ImplementationTarget,
        *args: Any,
        reference: str | None = None,
        hooks: list[HookInput] | None = None,
        capture: bool = False,
        ephemeral: bool = False,
        escalate_to_interrupt: bool = False,
        cancel_timeout: float | None = None,
        prompt: AssignPrompt | None = None,
        state_requires: list[StateRequirement] | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[object]:
        """Refuse: a local task cannot call.

        Raises:
            NoCallerError: Always.
        """
        raise _no_caller(self.id)
        yield  # an async generator, like every task's aiterate

    async def acall_raw(
        self,
        kwargs: dict[str, JsonValue] | None = None,
        *,
        action: CallTarget | None = None,
        implementation: ImplementationTarget | None = None,
        reference: str | None = None,
        hooks: list[HookInput] | None = None,
        capture: bool = False,
        ephemeral: bool = False,
        escalate_to_interrupt: bool = False,
        cancel_timeout: float | None = None,
        prompt: AssignPrompt | None = None,
        state_requires: list[StateRequirement] | None = None,
    ) -> object:
        """Refuse: a local task cannot call.

        Raises:
            NoCallerError: Always.
        """
        raise _no_caller(self.id)

    async def aiterate_raw(
        self,
        kwargs: dict[str, JsonValue] | None = None,
        *,
        action: CallTarget | None = None,
        implementation: ImplementationTarget | None = None,
        reference: str | None = None,
        hooks: list[HookInput] | None = None,
        capture: bool = False,
        ephemeral: bool = False,
        escalate_to_interrupt: bool = False,
        cancel_timeout: float | None = None,
        prompt: AssignPrompt | None = None,
        state_requires: list[StateRequirement] | None = None,
    ) -> AsyncIterator[object]:
        """Refuse: a local task cannot call.

        Raises:
            NoCallerError: Always.
        """
        raise _no_caller(self.id)
        yield  # an async generator, like every task's aiterate_raw


def _should_retry(
    lost: "AgentLost", attempt: int, attempts: int, if_started: bool
) -> bool:
    return attempt < attempts and (not lost.started or if_started)


def retry(
    call: Callable[..., T],
    *args: Any,
    attempts: int = 3,
    if_started: bool = False,
    **kwargs: Any,
) -> T:
    """Call ``call(*args, **kwargs)``, again when its agent is lost and that is safe.

    Safe means the lost step never started, or ``if_started=True``: you know running it
    again is fine. What running it again would do (``AgentLost.effects``) is information
    for you, never this function's decision. Other exceptions are not retried.
    """
    for attempt in range(1, attempts + 1):
        try:
            return call(*args, **kwargs)
        except AgentLost as lost:
            if not _should_retry(lost, attempt, attempts, if_started):
                raise
    raise AssertionError("unreachable: the last attempt returns or raises")


async def aretry(
    call: Callable[..., T | Awaitable[T]],
    *args: Any,
    attempts: int = 3,
    if_started: bool = False,
    **kwargs: Any,
) -> T:
    """:func:`retry`, awaiting ``call``."""
    for attempt in range(1, attempts + 1):
        try:
            value = call(*args, **kwargs)
            if inspect.isawaitable(value):
                return await value
            return value
        except AgentLost as lost:
            if not _should_retry(lost, attempt, attempts, if_started):
                raise
    raise AssertionError("unreachable: the last attempt returns or raises")


def _level(level: LogLevel | str) -> int:
    name = str(getattr(level, "value", level) or "INFO").upper()
    return logging.getLevelNamesMapping().get(name, logging.INFO)


def is_task(obj: object) -> bool:
    """Whether ``obj`` (possibly ``Optional``/``Annotated``) is a task class."""
    from arkitekt_spec.declare.agents.types import unwrap_injectable

    cls = unwrap_injectable(obj)
    return isinstance(cls, type) and getattr(cls, TASK_MARKER, False) is True


if TYPE_CHECKING:  # the type checker proves LocalTask is a Task

    def _local_task_is_a_task(task: LocalTask) -> Task:
        return task


__all__ = [
    "TASK_MARKER",
    "AssignmentHook",
    "HookInput",
    "HookKind",
    "LocalTask",
    "LogLevel",
    "Task",
    "is_task",
]
