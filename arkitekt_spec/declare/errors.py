"""Custom exceptions for Rekuest."""


class RekuestError(Exception):
    """Base class for all Rekuest exceptions."""


class CriticalCallError(RekuestError):
    """Raised when a critical error occurs during a remote call."""


class ErrorCallError(RekuestError):
    """Raised when an error occurs during a remote call."""


class NonDeterministicWorkflow(RekuestError):
    """A resumed workflow took a different path than the run it resumes.

    A workflow is resumed by running its code again against what the first run recorded;
    that only works if the code takes the same path. Here it asked for a value of one
    kind where the first run recorded another, or called a different action under the
    same call key. Outside values belong in ``task.record(...)`` or a call.
    """


class StateChanged(RekuestError):
    """A guarded state changed while the workflow was down: something other than its own
    calls changed it, or its agent restarted and set it up again. ``task.guard`` raises it
    when a resumed workflow enters the guard again."""


class NotAWorkflowError(RekuestError):
    """A plain action called another action. Only a workflow may: ``@app.workflow``."""


class DeniedError(RekuestError):
    """A person refused to let a call run: the server held the child for approval, and
    it was denied. Nothing ran. Raised at the call, which decides what that means.

    Attributes:
        answer: What the person said, if anything.
        task: The id of the denied child task.
    """

    def __init__(self, answer: str | None = None, *, task: str | None = None) -> None:
        super().__init__(
            f"The call was denied: {answer}" if answer else "The call was denied."
        )
        self.answer = answer
        self.task = task


class DismissedError(RekuestError):
    """A person dismissed an ask instead of answering it. Nothing was answered: raised at the
    ask, which decides what that means (uncaught, it fails the task like any error).

    Attributes:
        answer: What the person said, if anything.
        task: The id of the task that asked.
    """

    def __init__(self, answer: str | None = None, *, task: str | None = None) -> None:
        super().__init__(
            f"The ask was dismissed: {answer}" if answer else "The ask was dismissed."
        )
        self.answer = answer
        self.task = task


class NotDeclaredError(RekuestError):
    """A task asked or informed through a blok made at run time, or called an action found
    at run time, but its action does not declare it may (``dynamic_asks``/``dynamic_informs``/
    ``dynamic_calls``)."""


class BlokRefused(RekuestError):
    """The server could not make the blok a task asked or informed with: its BSX does not
    parse, or its args, bindings or services do not fit. (What the UI catalog lacks is no
    refusal: the server stores it as a finding, and the UI draws it as an inline error.) Nothing
    was shown and the task is not held. ``reason`` says why, so the blok can be fixed and
    sent again (an LLM writing BSX reads it).

    Attributes:
        reason: Why the server refused it.
        task: The id of the task that sent it.
    """

    def __init__(self, reason: str, *, task: str | None = None) -> None:
        super().__init__(f"The blok was refused: {reason}")
        self.reason = reason
        self.task = task


STATE_PRECONDITION = "STATE_PRECONDITION"
"""The code a ``FAILED`` task carries when its agent's state did not match the call's
``state_requires``: nothing of the action ran."""


class StatePreconditionFailed(ErrorCallError):
    """A call's ``state_requires`` did not hold on its agent's state, so nothing of the
    action ran. Raised at the call. The message names every requirement that failed
    with the value found.

    It is an :class:`ErrorCallError`, so code that already handles failed calls handles
    this one; catch it first to tell "the state was not what I expected" from a failure
    of the action itself.

    Attributes:
        task: The id of the refused task, when known.
    """

    def __init__(self, message: str, *, task: str | None = None) -> None:
        super().__init__(message)
        self.task = task


OBJECT_GONE = "OBJECT_GONE"
"""The code a ``FAILED`` task carries when a memory structure it was given no longer exists:
nothing of the action ran."""


class ObjectGone(ErrorCallError):
    """A memory structure handed to a call no longer exists, so nothing of the action ran.
    Raised at the call.

    The agent that kept it was restarted, or the workflow it was made in ended or collected
    it. A resumed workflow meets this when that agent went down too: the calls that made
    the object return its recorded reference. Calling again with it cannot help; make the
    object again, if a second one will do.

    Attributes:
        task: The id of the refused task, when known.
    """

    def __init__(self, message: str, *, task: str | None = None) -> None:
        super().__init__(message)
        self.task = task


MEMORY_FULL = "MEMORY_FULL"
"""The code a ``FAILED`` task carries when what it returned did not fit in its app's
``memory_limit``."""


class MemoryFull(ErrorCallError):
    """What an action returned did not fit in its app's ``memory_limit``. Raised at the call.

    Unlike :class:`ObjectGone`, the action did run: its result was thrown away. Let go of
    what the workflow no longer needs (``task.collect``) and call it again, if running it
    twice will do.

    Attributes:
        task: The id of the failed task, when known.
    """

    def __init__(self, message: str, *, task: str | None = None) -> None:
        super().__init__(message)
        self.task = task


def failed_call(
    message: str | None, code: object, *, task: str | None = None
) -> ErrorCallError:
    """The error of a call whose task ended ``FAILED``, by the code it carries."""
    if code == STATE_PRECONDITION:
        return StatePreconditionFailed(
            message or "The agent's state does not match.", task=task
        )
    if code == OBJECT_GONE:
        return ObjectGone(message or "An object it was given is gone.", task=task)
    if code == MEMORY_FULL:
        return MemoryFull(message or "The app's memory is full.", task=task)
    return ErrorCallError(message)


class AgentLost(RekuestError):
    """The agent running a call died while it ran. Not a failure: how it ended is unknown.

    Raised at the call, for whoever made it to decide: send it again, go on without it,
    or ask a person (``task.hold``). What is known comes with it:

    Attributes:
        started: Whether the task was ever picked up. If not, nothing ran, and sending it
            again is always safe.
        last_progress: The last progress it reported, if any.
        effects: What running it again would do to the world (the implementation's
            claim, ``"UNKNOWN"`` when it made none). Information, not a rule.
        task: The id of the lost task.
    """

    def __init__(
        self,
        message: str | None = None,
        *,
        started: bool = True,
        last_progress: int | None = None,
        effects: str | None = None,
        task: str | None = None,
    ) -> None:
        super().__init__(message or "The agent running this call died while it ran.")
        self.started = started
        self.last_progress = last_progress
        self.effects = effects or "UNKNOWN"
        self.task = task

    @classmethod
    def from_details(
        cls,
        details: dict | None,
        *,
        message: str | None = None,
        task: str | None = None,
    ) -> "AgentLost":
        """Build it from what the server recorded on the LOST event."""
        details = details or {}
        return cls(
            details.get("reason") or message,
            started=bool(details.get("started", True)),
            last_progress=details.get("last_progress"),
            effects=details.get("effects"),
            task=task,
        )


class RootOnlyCallError(RekuestError):
    """Raised when a call is made through the client while a task is running.

    A call through a :class:`~rekuest.client.client.Rekuest` is a *root*: it goes over the
    client's own postman with no parent. Inside a running task a call is that task's
    child, over the agent's socket and parented to its assignment -- which only the task
    knows -- so the client refuses rather than quietly making a sibling of the task it
    should have been a child of.

    The client-side counterpart of
    :class:`~rekuest.postmans.errors.RootOnlyAssignError`, which is the transport
    refusing the same mistake from the other end.
    """


class AppContextError(RekuestError):
    """A run's app context does not fit what the app declared.

    An app declares at most one app-context class; a run must then pass an
    instance of it (``run(app, context=...)``), and a run of an app that
    declares none must pass nothing. Raised before the agent starts, so the
    mismatch never reaches a hook or an action.
    """


class RegistryFrozenError(RekuestError):
    """Raised when something is registered on an app that is already running.

    An app is configured, then entered. What it offers is fixed at the moment it
    connects, because that is what it told the server; registering afterwards would
    add something the server never heard about and no caller can reach.
    """


class AppDeclarationError(ExceptionGroup):  # noqa: N818 -- an error, and a group of them
    """An app cannot be assembled: every problem found, each with where it was declared.

    Each member is the original exception, noted with the line that declared what
    failed (``file:line: what``) and carrying it as ``declared_at``.
    """
