"""Tool registry and the Cordis tool execution pipeline."""

import asyncio
import inspect
import json
import math
from typing import Any, Awaitable, Callable, Dict, List, Optional, Union

from dsh.cordis.plugin import Plugin
from dsh.cordis.schema import Schema
from dsh.cordis.errors import ThrownValueError
from dsh.cordis.utils import Tracker
from dsh.cordis.json_text import stringify_json
from dsh.llm.error import HarnessError, stringify_value
from dsh.core.json_schema import (
    JsonSchemaError, assert_supported_json_schema, assert_object_json_schema,
    validate_json_schema_value, assertSupportedJsonSchema,
    assertObjectJsonSchema, validateJsonSchemaValue,
)
from dsh.core.session.json import FrozenDict, FrozenList


TOOL_ABORTED = "ABORTED"
TOOL_ABORTED_BEFORE_DISPATCH = "ABORTED_BEFORE_DISPATCH"
TOOL_RUNTIME_SCHEDULER = "TOOL_RUNTIME_SCHEDULER"
TOOL_NOT_FOUND = "UNKNOWN_TOOL"
TOOL_ARGS_INVALID = "INVALID_ARGS"
_MISSING_SIGNAL = object()
_MISSING_META = object()
RUN_CODE_NAME = "run_code"


class ToolNotFoundError(HarnessError):
    def __init__(self, tool_name: str, reachable_from: Optional[str] = None):
        message = ('unknown tool "%s"' % tool_name if reachable_from is None
                   else 'unknown tool "%s": %s' % (tool_name, reachable_from))
        super().__init__(message, TOOL_NOT_FOUND)


class ToolArgsError(HarnessError):
    def __init__(self, tool_name: str, violations: List[str]):
        self.violations = violations
        super().__init__("invalid arguments: %s" % "; ".join(violations), TOOL_ARGS_INVALID)


class ToolContextUnavailableError(HarnessError):
    def __init__(self, message, cause=None):
        super().__init__(message, 'TOOL_CONTEXT_UNAVAILABLE', cause=cause)


class ToolOutputError(HarnessError):
    def __init__(self, tool_name: str, violations: List[str]):
        self.violations = violations
        super().__init__('tool "%s" returned invalid output: %s' %
                         (tool_name, "; ".join(violations)), "INVALID_TOOL_OUTPUT")


class ToolActivationError(HarnessError):
    def __init__(self, name: str, cause: BaseException):
        super().__init__('cannot resolve availability of tool "%s"' % name,
                         "TOOL_ACTIVATION_FAILED")
        self.cause = cause
        self.__cause__ = cause


class ToolExecutorUnavailableError(HarnessError):
    def __init__(self):
        super().__init__("The selected tool executor is unavailable. Load an executor in this composition before running the agent.",
                         "TOOL_EXECUTOR_UNAVAILABLE")


class ToolBatchExecutionError(RuntimeError):
    def __init__(self, cause: BaseException, partial: Dict[str, Any]):
        super().__init__('Tool batch execution failed')
        self.cause = cause
        self.__cause__ = cause
        self.partial = partial


class ResolvedToolSet:
    """A step's admission, retaining registration identity and exact scope."""

    def __init__(self, service: Any, agent: Any, view: Dict[str, Any], admitted: Dict[str, Any]):
        self._service = service
        self._agent = agent
        self._registrations = view["registrations"]
        self._admitted = admitted
        self._closed = False

    def dispose(self) -> None:
        self._closed = True

    def view(self, scope: Any = None) -> Dict[str, Any]:
        if self._closed or scope is not self._agent:
            return {}
        current = self._service._view(self._agent)
        return {name: definition for name, definition in self._admitted.items()
                if current["visible"].get(name) is definition
                and current["registrations"].get(name) is self._registrations.get(name)}


class CodeRunFailedError(HarnessError):
    def __init__(self, message: str):
        super().__init__(message, "CODE_RUN_FAILED")


def _schema_violations(value: Any, schema: Any, path: str = "value") -> List[str]:
    return validate_json_schema_value(schema, value, path)


def _json_snapshot(value: Any) -> Any:
    holder: List[Any] = [None]
    active = set()
    tasks: List[Any] = [("visit", value, holder, 0)]
    while tasks:
        task = tasks.pop()
        if task[0] == "leave":
            active.remove(task[1])
            continue
        _, candidate, parent, key = task
        candidate_type = type(candidate)
        if candidate is None or candidate_type in (str, bool, int):
            parent[key] = candidate
            continue
        if candidate_type is float:
            if (not math.isfinite(candidate)
                    or (candidate == 0.0 and math.copysign(1.0, candidate) < 0)):
                raise TypeError("value must be losslessly JSON-serializable")
            parent[key] = candidate
            continue
        if candidate_type not in (dict, list, FrozenDict, FrozenList):
            raise TypeError("value must be losslessly JSON-serializable")
        identity = id(candidate)
        if identity in active:
            raise TypeError("value must be losslessly JSON-serializable")
        active.add(identity)
        tasks.append(("leave", identity))
        if candidate_type in (dict, FrozenDict):
            clone: Any = {}
            parent[key] = clone
            entries = list(candidate.items())
            for child_key, child in entries:
                if type(child_key) is not str:
                    raise TypeError("value must be losslessly JSON-serializable")
            for child_key, child in reversed(entries):
                tasks.append(("visit", child, clone, child_key))
        else:
            clone = [None] * len(candidate)
            parent[key] = clone
            for index in range(len(candidate) - 1, -1, -1):
                tasks.append(("visit", candidate[index], clone, index))
    return holder[0]


def _assert_supported_schema(schema: Any, path: str = "schema") -> None:
    assert_supported_json_schema(schema, path)


def _deep_freeze(value: Any) -> Any:
    holder: List[Any] = [None]
    tasks: List[Any] = [("visit", value, holder, 0)]
    while tasks:
        task = tasks.pop()
        if task[0] == "freeze":
            _, parent, key, mutable, kind = task
            parent[key] = FrozenDict(mutable) if kind == "dict" else FrozenList(mutable)
            continue
        _, candidate, parent, key = task
        if type(candidate) in (dict, FrozenDict):
            mutable: Any = {}
            parent[key] = mutable
            tasks.append(("freeze", parent, key, mutable, "dict"))
            for child_key, child in reversed(list(candidate.items())):
                tasks.append(("visit", child, mutable, child_key))
        elif type(candidate) in (list, FrozenList):
            mutable = [None] * len(candidate)
            parent[key] = mutable
            tasks.append(("freeze", parent, key, mutable, "list"))
            for index in range(len(candidate) - 1, -1, -1):
                tasks.append(("visit", candidate[index], mutable, index))
        else:
            parent[key] = candidate
    return holder[0]


class _FusedSignal:
    def __init__(self, caller: Any, wrapper: Any):
        from dsh.core.abort import AbortController
        from dsh.core.cancellation import subscribe_abort
        self._caller = caller
        self._wrapper = wrapper
        self._controller = AbortController()
        self._dom_listeners = {}
        self._relays = []
        self._disposed = False
        self._sync_abort()
        if not self._controller.signal.aborted:
            try:
                self._relays.append(subscribe_abort(caller, self._abort))
                if not self._controller.signal.aborted:
                    self._relays.append(subscribe_abort(wrapper, self._abort))
                if self._controller.signal.aborted:
                    self.dispose()
            except Exception:
                self.dispose()
                raise

    def _abort(self, reason: Any) -> None:
        self._controller.abort(reason)
        self.dispose()

    def _sync_abort(self) -> None:
        if self._disposed or self._controller.signal.aborted:
            return
        # The reference gives an already-aborted wrapper priority. Event
        # adapters also need this check before their async relay gets a tick.
        for source in (self._wrapper, self._caller):
            if ToolsService._is_aborted(source):
                self._abort(getattr(source, "reason", None))
                return

    def is_set(self) -> bool:
        self._sync_abort()
        return self._controller.signal.aborted

    @property
    def aborted(self) -> bool:
        return self.is_set()

    @property
    def reason(self) -> Any:
        self._sync_abort()
        return self._controller.signal.reason

    def add_listener(self, event: str, callback: Callable[..., Any]) -> Callable[[], None]:
        self._sync_abort()
        return self._controller.signal.add_listener(event, callback)

    def addEventListener(self, event, callback, options=None):
        self._sync_abort()
        if event != 'abort' or not callable(callback):
            return
        capture = options if type(options) is bool else bool((options or {}).get('capture', False))
        key = (event, id(callback), capture)
        if key in self._dom_listeners:
            return
        once = bool((options or {}).get('once', False)) if isinstance(options, dict) else False
        def wrapped(_event):
            from types import SimpleNamespace
            if once:
                self.removeEventListener(event, callback, capture)
            callback(SimpleNamespace(type='abort', target=self, currentTarget=self))
        self._dom_listeners[key] = wrapped
        self._controller.signal.addEventListener(event, wrapped, options)

    def remove_listener(self, event: str, callback: Callable[..., Any]) -> None:
        self._controller.signal.remove_listener(event, callback)

    def removeEventListener(self, event, callback, options=None):
        capture = options if type(options) is bool else bool((options or {}).get('capture', False))
        wrapped = self._dom_listeners.pop((event, id(callback), capture), None)
        if wrapped is not None:
            self._controller.signal.removeEventListener(event, wrapped, options)

    def throw_if_aborted(self):
        self._sync_abort()
        self._controller.signal.throw_if_aborted()

    throwIfAborted = throw_if_aborted

    async def wait_aborted(self):
        self._sync_abort()
        await self._controller.signal.wait_aborted()

    wait = wait_aborted

    def dispose(self) -> None:
        self._disposed = True
        relays, self._relays = self._relays, []
        for detach in relays:
            detach()


class _ToolLayer:
    def __init__(self) -> None:
        self.tools: Dict[str, "Tool"] = {}
        self.registrations: Dict[str, Any] = {}
        self.restrictions: List[Dict[str, Any]] = []
        self.guards: List[Callable[[Any], Optional[str]]] = []
        self.mode: Optional[str] = None

    def admits(self, name: str) -> bool:
        for restriction in self.restrictions:
            allow = restriction.get("allow")
            deny = restriction.get("deny")
            if allow is not None and name not in allow:
                return False
            if deny is not None and name in deny:
                return False
        return True


class Tool:
    """A registered tool definition with legacy and canonical-output support."""

    def __init__(self, name: str, description: str, parameters: Dict[str, Any],
                 handler: Callable[..., Any], execution_mode: str = "parallel",
                 present_call: Optional[Callable[[Dict[str, Any]], Any]] = None,
                 present_result: Optional[Callable[..., Any]] = None,
                 output: Optional[Dict[str, Any]] = None,
                 finalize_content: Optional[Callable[..., Any]] = None,
                 timeout_ms: Optional[float] = None,
                 concurrency_classifier: Optional[Callable[[Any], Any]] = None,
                 canonical: bool = False,
                 project_content: Optional[Callable[..., Any]] = None,
                 validate_input: Optional[Callable[[Dict[str, Any], Any], Awaitable[List[str]]]] = None):
        self.name = name
        self.description = description
        self.parameters = parameters
        self._validate_input = validate_input
        self.handler = handler
        self.execution_mode = execution_mode if execution_mode in ("parallel", "exclusive") else "parallel"
        self._present_call = present_call
        self._present_result = present_result
        self.output = output
        self.finalize_content = finalize_content
        self.project_content = project_content
        self.timeout_ms = timeout_ms
        self.concurrency_classifier = concurrency_classifier
        self.canonical = canonical

    def to_schema(self) -> Dict[str, Any]:
        return {"type": "function", "function": self.schema()}

    def schema(self) -> Dict[str, Any]:
        return {"name": self.name, "description": self.description,
                "parameters": _json_snapshot(self.parameters)}

    def validate_arguments(self, args: Any) -> List[str]:
        # External providers can own a richer parameter dialect. Always check
        # the JSON object boundary before handing arguments to their validator.
        schema = self.parameters if self._validate_input is None else {"type": "object"}
        return _schema_violations(args, schema, "")

    def present_call(self, args: Any) -> Any:
        if self._present_call is None or self.validate_arguments(args):
            return None
        try:
            return _json_snapshot(self._present_call(args))
        except Exception:
            return None

    def present_result(self, args: Any, result: Any) -> Any:
        if self._present_result is None or self.validate_arguments(args):
            return None
        try:
            return _json_snapshot(self._present_result(args, result))
        except Exception:
            return None

    async def execute(self, args: Dict[str, Any],
                      run_context: Optional["ToolRunContext"] = None,
                      ctx: Any = None) -> Any:
        if self.canonical:
            violations = self.validate_arguments(args)
            if not violations and self._validate_input is not None:
                # Only an awaited validator introduces a cancellation point here.
                # Keep ordinary tool registration and synchronous validation lean.
                from dsh.core.abort import abort_reason_error
                from dsh.core.cancellation import aborted

                violations = await self._validate_input(self.parameters, args)
                signal = getattr(run_context, "signal", None)
                if aborted(signal):
                    raise abort_reason_error(signal)
                if not isinstance(violations, list) or not all(isinstance(issue, str) for issue in violations):
                    raise TypeError('tool "%s" validateInput must return a list of violations' % self.name)
            if violations:
                raise ToolArgsError(self.name, violations)
            result = self.handler(args, run_context)
            return await result if inspect.isawaitable(result) else result
        tool_call_id = getattr(run_context, "call_id", "")
        session = getattr(run_context, "session", None)
        agent = getattr(run_context, "agent", None)
        signal = getattr(run_context, "signal", None)
        exec_input = run_context
        sig = inspect.signature(self.handler)
        params = sig.parameters
        param_names = list(params.keys())
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())

        if len(param_names) >= 2 and param_names[0] in ("tool_call_id", "call_id") and param_names[1] in ("params", "args", "arguments"):
            kw = {}
            if "tool_call_id" in params:
                kw["tool_call_id"] = tool_call_id or ""
            elif "call_id" in params:
                kw["call_id"] = tool_call_id or ""
            if "params" in params:
                kw["params"] = args
            elif "args" in params:
                kw["args"] = args
            elif "arguments" in params:
                kw["arguments"] = args
            if "session" in params:
                kw["session"] = session
            if "ctx" in params:
                kw["ctx"] = ctx
            if "agent" in params:
                kw["agent"] = agent
            if "signal" in params:
                kw["signal"] = signal
            if "exec_input" in params:
                kw["exec_input"] = exec_input
            res = self.handler(**kw)
        elif len(param_names) == 1 and not has_var_kw and (param_names[0] in ("params", "args", "arguments", "_") or not any(k in args for k in param_names)):
            res = self.handler(args)
        else:
            call_kw = dict(args)
            if "params" in params and "params" not in call_kw:
                call_kw["params"] = args
            elif "args" in params and "args" not in call_kw:
                call_kw["args"] = args
            elif "arguments" in params and "arguments" not in call_kw:
                call_kw["arguments"] = args
            if "ctx" in params or has_var_kw:
                call_kw["ctx"] = ctx
            if "session" in params or has_var_kw:
                call_kw["session"] = session
            if "agent" in params or has_var_kw:
                call_kw["agent"] = agent
            if "signal" in params or has_var_kw:
                call_kw["signal"] = signal
            if "exec_input" in params or has_var_kw:
                call_kw["exec_input"] = exec_input
            if "exec" in params:
                call_kw["exec"] = exec_input
            if "tool_call_id" in params or has_var_kw:
                call_kw["tool_call_id"] = tool_call_id
            if not has_var_kw:
                call_kw = {k: v for k, v in call_kw.items() if k in params}
            res = self.handler(**call_kw)

        if inspect.isawaitable(res):
            res = await res
        return res


class _NeverAbortedSignal:
    """Loop-independent cancellation token for the legacy None adapter."""
    aborted = False

    def is_set(self) -> bool:
        return False

    async def wait(self) -> None:
        await asyncio.get_running_loop().create_future()


class ToolExecutionInput:
    """Caller-owned fields for one tool invocation."""

    def __init__(self, call_id: str, name: str, arguments: Any,
                 agent: Optional[Any] = None, signal: Any = _MISSING_SIGNAL,
                 session: Optional[Any] = None, root_call_id: Optional[str] = None,
                 parent: Optional[Any] = None,
                 metadata: Optional[Dict[str, Any]] = None, **kwargs: Any):
        self.call_id = call_id
        self.callId = call_id
        self.name = name
        self.arguments = arguments
        self.agent = agent
        self.session = session if session is not None else getattr(agent, "session", None)
        if signal is _MISSING_SIGNAL:
            raise TypeError("ToolExecutionInput signal is required and caller-owned")
        # ``None`` is accepted only for the legacy loop adapter, whose public
        # signature predates required cancellation.
        self.signal = signal if signal is not None else _NeverAbortedSignal()
        self.root_call_id = root_call_id or kwargs.get("rootCallId")
        self.rootCallId = self.root_call_id
        self.parent = parent
        self.toolSet = kwargs.get("toolSet", kwargs.get("tool_set"))
        self.schema = kwargs.get("schema")
        self.metadata = dict(metadata or kwargs.get("call_metadata") or {})

    def get(self, name: str, default: Any = None) -> Any:
        return getattr(self, name, default)

    def __getitem__(self, name: str) -> Any:
        return getattr(self, name)


class ToolRunContext(ToolExecutionInput):
    """Registry-owned execution identity passed to every modern handler."""

    def __init__(self, source: ToolExecutionInput):
        object.__setattr__(self, "_sealed", False)
        super().__init__(source.call_id, source.name, _deep_freeze(_json_snapshot(source.arguments)),
                         agent=source.agent, signal=source.signal, session=source.session,
                         root_call_id=source.root_call_id or source.call_id,
                         parent=source.parent, metadata=source.metadata, toolSet=source.toolSet,
                         schema=source.schema)
        self.token = object()
        self._additional_contexts: List[Any] = []
        self._concludes_turn = False
        self._prepared_kind = "dispatch"
        self._prepared_result: Optional[ToolExecutionResult] = None
        self._caller_signal = source.signal
        self._body_invoked = False
        self._approval_cancelled = False
        self._finalizer: Optional[Callable[..., Any]] = None
        self._projector: Optional[Callable[..., Any]] = None
        self._finished = False
        object.__setattr__(self, "_sealed", True)

    def __setattr__(self, name: str, value: Any) -> None:
        if (getattr(self, "_sealed", False) and not name.startswith("_")
                and (name != "signal" or getattr(self, "_finished", False))):
            raise AttributeError("tool execution identity is readonly")
        object.__setattr__(self, name, value)

    def defer_context(self, context: Any) -> None:
        self._additional_contexts.append(context)

    def deferContext(self, context: Any) -> None:
        self.defer_context(context)

    def conclude_turn(self) -> None:
        self._concludes_turn = True

    def concludeTurn(self) -> None:
        self.conclude_turn()


class ToolExecutionResult:
    """Normalized execution-local result."""

    def __init__(self, content: List[Dict[str, Any]], is_error: bool = False,
                 error: Optional[Dict[str, Any]] = None,
                 meta: Any = _MISSING_META,
                 concludes_turn: bool = False,
                 additional_contexts: Optional[List[Any]] = None,
                 value: Any = None):
        object.__setattr__(self, "_frozen", False)
        self.content = content
        self.is_error = is_error
        self.error = error
        self.meta = None if meta is _MISSING_META else meta
        self._meta_present = meta is not _MISSING_META
        self.concludes_turn = concludes_turn
        self.additional_contexts = additional_contexts or []
        self.value = value

    def __setattr__(self, name: str, value: Any) -> None:
        if getattr(self, "_frozen", False):
            raise AttributeError("tool execution result is readonly")
        if name == "meta":
            object.__setattr__(self, "_meta_present", True)
        object.__setattr__(self, name, value)

    def freeze(self) -> "ToolExecutionResult":
        if self._frozen:
            return self
        self.content = _deep_freeze(self.content)
        if self.error is not None:
            self.error = _deep_freeze(self.error)
        if self.meta is not None:
            self.meta = _deep_freeze(self.meta)
        self.additional_contexts = _deep_freeze(self.additional_contexts)
        self.value = _deep_freeze(self.value)
        object.__setattr__(self, "_frozen", True)
        return self

    @property
    def isError(self) -> bool:
        return self.is_error

    @classmethod
    def from_raw(cls, raw: Any, is_error: bool = False,
                 error_info: Optional[Dict[str, Any]] = None) -> "ToolExecutionResult":
        if isinstance(raw, ToolExecutionResult):
            return raw
        if isinstance(raw, str):
            text = raw
        elif isinstance(raw, (dict, list)):
            text = json.dumps(raw, ensure_ascii=False, indent=2)
        else:
            text = str(raw)
        return cls([{"type": "text", "text": text}], is_error=is_error,
                   error=error_info, value=None if is_error else raw)


def _error_message(error: Any) -> Any:
    try:
        if isinstance(error, ThrownValueError):
            error = error.value
        if isinstance(error, BaseException):
            missing = object()
            if inspect.getattr_static(error, 'message', missing) is missing:
                message = getattr(error, 'message', missing)
                return str(error) if message is missing else message
            # Source preserves Error.message even when it is not a string.
            return getattr(error, 'message')
        if isinstance(error, dict):
            message = error.get('message')
        elif inspect.getattr_static(error, 'message', _MISSING_META) is _MISSING_META:
            message = getattr(error, 'message', None)
        else:
            message = getattr(error, 'message')
        return message if isinstance(message, str) else stringify_value(error)
    except Exception:
        return '<unprintable thrown value>'


def _error_result(error: BaseException) -> ToolExecutionResult:
    if isinstance(error, ThrownValueError):
        error = error.value
    message = _error_message(error)
    failure: Dict[str, Any] = {"message": message}
    try:
        if isinstance(error, HarnessError):
            failure['info'] = {"name": error.name, "code": error.code}
    except Exception:
        pass
    return ToolExecutionResult([{"type": "text", "text": "Error: " + stringify_value(message)}],
                               is_error=True, error=failure)


def _decision_contexts(decision: Dict[str, Any]) -> List[Any]:
    return list(decision.get("additionalContexts", decision.get("additional_contexts", [])) or [])


class ToolsService:
    """Core catalog plus pre/around/post execution orchestration."""

    def __init__(self, ctx: Any, config: Optional[Dict[str, Any]] = None, contract_version: int = 3):
        self.ctx = ctx
        self.contract_version = contract_version
        self._root_executor = None
        self._scoped_executors = {}
        self._tools: Dict[str, Tool] = {}
        self._cordis_tracker = Tracker(property_name="ctx")
        self._global_layer = _ToolLayer()
        self._global_layer.tools = self._tools
        self._scoped_layers: Dict[Any, _ToolLayer] = {}
        self._code_transport: Optional[Tool] = None
        config = config or {}
        if contract_version == 4:
            for removed in ("mode", "maxParallelSubCalls"):
                if config.get(removed) is not None:
                    raise ValueError('tools.%s has been removed; mount a tool executor instead' % removed)
        self.mode = config.get("mode") or "native"
        if self.mode == "ptc":
            self.mode = "code"
        if self.mode not in ("native", "code", "both"):
            raise ValueError("tools mode must be native, code, or both")
        self.max_parallel_sub_calls = config.get("maxParallelSubCalls", 10)
        if (not isinstance(self.max_parallel_sub_calls, int)
                or isinstance(self.max_parallel_sub_calls, bool)
                or self.max_parallel_sub_calls <= 0):
            raise ValueError("maxParallelSubCalls must be a positive integer")
        self._mount_prompt_surface()

    def _mount_prompt_surface(self) -> None:
        system_prompt = self._optional_service("systemPrompt")
        if system_prompt is None:
            return
        if hasattr(system_prompt, "tools"):
            system_prompt.tools(self._describe_context if self.contract_version == 4 else
                                lambda context: self.schemas(self._prompt_scope(context)))
        if self.mode != "native":
            self._mount_code_prompt_sections(system_prompt)

    @staticmethod
    def _prompt_scope(context: Any) -> Any:
        if type(context) is dict:
            return context.get("scope")
        return getattr(context, "scope", None)

    def _describe_context(self, context: Any) -> Dict[str, Any]:
        scope = self._prompt_scope(context)
        tool_set = context.get("toolSet") if isinstance(context, dict) else getattr(context, "toolSet", None)
        executor = self._select_executor(scope)
        description = dict(executor.describe(self.definitions(scope, tool_set)))
        if description.get("knownNames") is None:
            description["knownNames"] = list(self._view(scope)["known"])
        return description

    def _select_executor(self, scope: Any = None) -> Any:
        record = None
        for key in reversed(self._scope_chain(scope)):
            record = self._scoped_executors.get(key)
            if record is not None:
                break
        if record is None:
            record = self._root_executor
        executor = record.get("executor") if record is not None else None
        if executor is None:
            raise ToolExecutorUnavailableError()
        return executor

    def set_executor(self, executor: Any) -> Callable[[], None]:
        scope = self._current_scope_context()
        existing = self._root_executor if scope is None else self._scoped_executors.get(scope)
        if existing is not None and existing.get("executor") is not None:
            raise RuntimeError("Only one tool executor may be registered in each scope")
        record = {"executor": executor}

        def lifecycle():
            for section in getattr(executor, "sections", ()):
                def text(context, section=section):
                    viewing_scope = self._prompt_scope(context)
                    if self._select_executor(viewing_scope) is not executor:
                        return ""
                    value = section["text"]
                    tool_set = context.get("toolSet") if isinstance(context, dict) else getattr(context, "toolSet", None)
                    return value(self.definitions(viewing_scope, tool_set)) if callable(value) else value
                contribution = dict(section, text=text)
                yield self.ctx.get("systemPrompt").section(contribution)
            if scope is None:
                self._root_executor = record
            else:
                self._scoped_executors[scope] = record
            yield lambda: record.update(executor=None)
        return self.ctx.effect(lifecycle, label="tools.setExecutor()")

    setExecutor = set_executor

    def _collapse_section(self) -> Dict[str, Any]:
        return {
            "name": "tools:code-only", "order": 90,
            "text": lambda context: (
                "`run_code` is the only tool you can call directly. Reach every "
                "tool declared by the SDK from inside the program."
                if self._mode_for(self._prompt_scope(context)) == "code" else ""),
        }

    def _sdk_section(self) -> Dict[str, Any]:
        return {
            "name": "tools:sdk", "order": 150,
            "text": lambda context: self.sdk_text(self._prompt_scope(context)),
        }

    def _mount_code_prompt_sections(self, system_prompt: Any) -> List[Callable[[], None]]:
        if system_prompt is None or not hasattr(system_prompt, "section"):
            return []
        disposers = []
        for section in (self._collapse_section(), self._sdk_section()):
            disposer = system_prompt.section(section)
            if callable(disposer):
                disposers.append(disposer)
        return disposers

    @staticmethod
    def _scope_context(scope: Any) -> Any:
        from dsh.core.scope import scope_of
        if scope is None:
            return None
        if "_parent" in getattr(scope, "__dict__", {}):
            return scope_of(scope)
        agent_ctx = getattr(scope, "ctx", None)
        if agent_ctx is not None:
            return scope_of(agent_ctx)
        # Legacy lightweight agent doubles have no tagged context.
        try:
            hash(scope)
        except TypeError:
            return None
        return scope

    def _current_scope_context(self) -> Any:
        from dsh.core.scope import scope_of
        return scope_of(self.ctx)

    def _scope_chain(self, scope: Any) -> List[Any]:
        from dsh.core.scope import scope_chain_of
        return list(reversed(scope_chain_of(self._scope_context(scope))))

    def _layer_for(self, scope_ctx: Any, create: bool = False) -> Optional[_ToolLayer]:
        if scope_ctx is None:
            return self._global_layer
        layer = self._scoped_layers.get(scope_ctx)
        if layer is None and create:
            layer = _ToolLayer()
            self._scoped_layers[scope_ctx] = layer
        return layer

    def _view(self, scope: Any = None) -> Dict[str, Any]:
        chain = self._scope_chain(scope)
        own_ctx = chain[-1] if chain else None
        own = self._layer_for(own_ctx)
        inherited: Dict[str, Tool] = dict(self._global_layer.tools)
        registrations = dict(self._global_layer.registrations)
        layers = []
        for scope_ctx in chain:
            layer = self._layer_for(scope_ctx)
            if layer is None:
                continue
            layers.append(layer)
            if layer is own:
                continue
            inherited.update(layer.tools)
            registrations.update(layer.registrations)
        visible: Dict[str, Tool] = {}
        known = {}
        restrictable = set()
        for name, tool in inherited.items():
            known[name] = None
            restrictable.add(name)
            if all(layer.admits(name) for layer in layers):
                visible[name] = tool
        if own is not None:
            for name, tool in own.tools.items():
                known[name] = None
                visible[name] = tool
                registrations[name] = own.registrations[name]
        if self._mode_for(scope) != "native":
            visible[RUN_CODE_NAME] = self._require_code_transport()
        return {"visible": visible, "known": known, "restrictable": restrictable,
                "registrations": {name: registrations.get(name) for name in visible}}

    def _mode_for(self, scope: Any = None) -> str:
        mode = self.mode
        for scope_ctx in self._scope_chain(scope):
            layer = self._layer_for(scope_ctx)
            if layer is not None and layer.mode is not None:
                mode = layer.mode
        return mode

    def _register_owned_cleanup(self, owner_ctx: Any, cleanup: Callable[[], None], label: str) -> None:
        if owner_ctx is not None and hasattr(owner_ctx, "effect"):
            owner_ctx.effect(lambda: cleanup, label=label)

    def _optional_service(self, name: str) -> Any:
        has_service = getattr(self.ctx, "has", None)
        if callable(has_service) and not has_service(name):
            return None
        getter = getattr(self.ctx, "get")
        try:
            return getter(name)
        except KeyError:
            if callable(has_service):
                raise
            return None

    def _require_code_runtime(self, mode: Optional[str] = None) -> Any:
        effective = mode or self.mode
        runtime = self._optional_service("codeRuntime")
        if runtime is None:
            raise RuntimeError(
                'dsh-tools: mode "%s" requires a code runtime - load a ctx.codeRuntime implementation or set tools mode to "native"' % effective)
        language = getattr(runtime, "language", None)
        if language not in ("python", "typescript"):
            raise RuntimeError(
                'dsh-tools: no SDK renderer registered for runtime language %r (known: "typescript", "python")' % language)
        return runtime

    def _peek_code_runtime(self) -> Any:
        return self._optional_service("codeRuntime")

    def _require_code_transport(self) -> Tool:
        language = getattr(self._peek_code_runtime(), "language", "typescript")
        if language == "python":
            description = (
                "Execute a Python program against the available tools. Takes two required "
                "arguments: `code`, the BODY of an async function (top-level `await` and "
                "`return` work), and `description`, a short summary of what the program does.")
            code_description = "The program: the body of an async Python function."
        elif language == "typescript":
            description = (
                "Execute a TypeScript program against the available tools. Takes two required "
                "arguments: `code`, the BODY of an async function (erasable syntax only; "
                "top-level `await` and `return` work), and `description`, a short summary.")
            code_description = "The program: the body of an async TypeScript function."
        else:
            raise RuntimeError(
                'dsh-tools: no run_code schema flavor registered for runtime language %r '
                '(known: "typescript", "python")' % language)
        parameters = {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": code_description},
                "description": {
                    "type": "string",
                    "description": "Clear, concise description of what this program does.",
                },
            },
            "required": ["code", "description"],
            "additionalProperties": False,
        }
        if self._code_transport is not None:
            self._code_transport.description = description
            self._code_transport.parameters = parameters
            return self._code_transport
        output = {
            "schema": {
                "type": "object",
                "properties": {
                    "logs": {"type": "array", "items": {"type": "string"}},
                    "result": {},
                },
                "required": ["logs"],
                "additionalProperties": False,
            },
            "render": self._render_run_code,
        }
        self._code_transport = Tool(
            RUN_CODE_NAME,
            description,
            parameters, self._execute_run_code, execution_mode="exclusive",
            present_call=lambda args: {
                "card": "generic", "title": args["description"],
                "kind": "execute", "rawInput": args["code"]},
            output=output, canonical=True)
        return self._code_transport

    @staticmethod
    def _render_run_code(_args: Any, value: Dict[str, Any]) -> List[Dict[str, str]]:
        parts = []
        logs = value.get("logs", [])
        if logs:
            parts.append("\n".join(logs))
        if "result" in value:
            result = value["result"]
            parts.append(result if isinstance(result, str) else json.dumps(
                result, ensure_ascii=False, indent=2))
        return [{"type": "text", "text": "\n".join(parts) if parts else
                 "(run_code completed with no output)"}]

    async def _execute_run_code(self, args: Dict[str, Any],
                                exec_input: ToolRunContext) -> Dict[str, Any]:
        if not args["description"].strip():
            raise ValueError("invalid description: expected a non-empty string")
        runtime = self._require_code_runtime(self._mode_for(exec_input.agent))
        functions: Dict[str, Callable[..., Any]] = {}
        condition = asyncio.Condition()
        waiting: List[Dict[str, Any]] = []
        active = 0
        exclusive_active = False
        dispatches = 0

        async def acquire(kind: str) -> None:
            nonlocal active, exclusive_active
            ticket = {"kind": kind}
            async with condition:
                waiting.append(ticket)
                while True:
                    position = waiting.index(ticket)
                    exclusive_ahead = any(
                        item["kind"] == "exclusive" for item in waiting[:position])
                    if kind == "exclusive":
                        ready = position == 0 and active == 0
                    else:
                        ready = (not exclusive_active and not exclusive_ahead
                                 and active < self.max_parallel_sub_calls)
                    if ready:
                        waiting.remove(ticket)
                        active += 1
                        if kind == "exclusive":
                            exclusive_active = True
                        return
                    await condition.wait()

        async def release(kind: str) -> None:
            nonlocal active, exclusive_active
            async with condition:
                active -= 1
                if kind == "exclusive":
                    exclusive_active = False
                condition.notify_all()

        async def append_session(name: str, data: Dict[str, Any]) -> None:
            session = exec_input.session
            if session is None or not hasattr(session, "append"):
                return
            returned = session.append(name, data)
            if inspect.isawaitable(returned):
                await returned

        async def shape_dispatch_log(dispatch: Dict[str, Any]) -> Any:
            try:
                return await self._carrier(exec_input).waterfall(
                    "tools/ptc-dispatch-log", dispatch,
                    lambda *_args: dispatch["content"])
            except Exception as error:
                logger = self._optional_service("logger")
                if logger is not None and hasattr(logger, "warn"):
                    logger.warn(
                        "tools: ptc-dispatch-log listener failed for %s: %s; "
                        "logging the original settled content" %
                        (dispatch["name"], _error_message(error)))
                return dispatch["content"]

        for schema in self._sdk_schemas(exec_input.agent):
            name = schema["name"]

            async def binding(raw_args: Any, tool_name: str = name) -> Any:
                nonlocal dispatches
                normalized = _json_snapshot(raw_args)
                logged_arguments = _json_snapshot(normalized)
                dispatches += 1
                sub_call_id = "%s:code:%d" % (exec_input.call_id, dispatches)
                nested_input = ToolExecutionInput(
                    sub_call_id, tool_name, normalized, agent=exec_input.agent,
                    signal=exec_input.signal, root_call_id=exec_input.root_call_id,
                    parent=exec_input.token)
                kind = self.execution_mode(nested_input)["kind"]
                await acquire(kind)
                try:
                    await append_session("tool/ptc-dispatch-start", {
                        "rootCallId": exec_input.root_call_id,
                        "parentCallId": exec_input.call_id,
                        "subCallId": sub_call_id,
                        "name": tool_name,
                        "arguments": logged_arguments,
                    })
                    result = await self.execute(nested_input)
                    dispatch = {
                        "exec": exec_input,
                        "agent": exec_input.agent,
                        "subCallId": sub_call_id,
                        "name": tool_name,
                        "isError": result.is_error,
                        "content": result.content,
                    }
                    logged_content = await shape_dispatch_log(dispatch)
                    await append_session("tool/ptc-dispatch", {
                        "rootCallId": exec_input.root_call_id,
                        "parentCallId": exec_input.call_id,
                        "subCallId": sub_call_id,
                        "name": tool_name,
                        "arguments": logged_arguments,
                        "isError": result.is_error,
                        "content": _json_snapshot(logged_content),
                    })
                finally:
                    await release(kind)
                for context in result.additional_contexts:
                    exec_input.defer_context(context)
                if result.concludes_turn:
                    exec_input.conclude_turn()
                if result.is_error:
                    raise RuntimeError(result.error.get("message", "tool call failed"))
                return _json_snapshot(result.value)

            functions[name] = binding

        request = {
            "program": args["code"],
            "bindings": [{
                "global": "tools", "functions": functions,
                "errorClass": {"name": "ToolCallError",
                               "memberNameProperty": "toolName"},
            }],
            "signal": exec_input.signal,
        }
        returned = runtime.run(request)
        run_result = await returned if inspect.isawaitable(returned) else returned
        if not isinstance(run_result, dict):
            run_result = {
                "logs": getattr(run_result, "logs", []),
                "value": getattr(run_result, "value", None),
                "error": getattr(run_result, "error", None),
            }
        error = run_result.get("error")
        if error:
            kind = error.get("kind", "runtime") if isinstance(error, dict) else getattr(error, "kind", "runtime")
            message = error.get("message", str(error)) if isinstance(error, dict) else getattr(error, "message", str(error))
            logs = list(run_result.get("logs", []))
            suffix = "\nCaptured output:\n%s" % "\n".join(logs) if logs else ""
            raise CodeRunFailedError("code run failed (%s): %s%s" % (kind, message, suffix))
        output = {"logs": _json_snapshot(list(run_result.get("logs", [])))}
        if "value" in run_result and run_result["value"] is not None:
            output["result"] = _json_snapshot(run_result["value"])
        return output

    def _sdk_schemas(self, scope: Any = None) -> List[Dict[str, Any]]:
        schemas = []
        for tool in self._view(scope)["visible"].values():
            if tool.name == RUN_CODE_NAME:
                continue
            schemas.append({"name": tool.name, "description": tool.description,
                            "parameters": _json_snapshot(tool.parameters),
                            "output": _json_snapshot(tool.output["schema"] if tool.output else {})})
        return schemas

    def sdk_text(self, scope: Any = None) -> str:
        mode = self._mode_for(scope)
        if mode == "native":
            return ""
        runtime = self._require_code_runtime(mode)
        schemas = sorted(self._sdk_schemas(scope), key=lambda item: item["name"])
        if runtime.language == "python":
            methods = []
            for schema in schemas:
                methods.append("    async def %s(self, args: Dict[str, Any]) -> Any: ..." % schema["name"])
            return ("## Writing code for run_code\n\n```python\n"
                    "from typing import Any, Dict\n\nclass Tools:\n%s\n\ntools: Tools\n```" %
                    ("\n".join(methods) if methods else "    pass"))
        members = ["  %s: (args: unknown) => Promise<unknown>;" % schema["name"]
                   for schema in schemas]
        return ("## Writing code for run_code\n\n```ts\ndeclare const tools: {\n%s\n};\n```" %
                "\n".join(members))

    def _register(self, tool_or_spec: Union[Tool, Dict[str, Any], str, None] = None,
                 description: Optional[str] = None,
                 parameters: Optional[Dict[str, Any]] = None,
                 handler: Optional[Callable[..., Any]] = None,
                 execution_mode: str = "parallel",
                 present_call: Optional[Callable[[Dict[str, Any]], Any]] = None,
                 present_result: Optional[Callable[[Any], Any]] = None,
                 name: Optional[str] = None,
                 registration_options: Optional[Dict[str, Any]] = None) -> Callable[[], None]:
        spec_name = name or (tool_or_spec if isinstance(tool_or_spec, str) else None)
        if isinstance(tool_or_spec, Tool):
            tool = tool_or_spec
        elif isinstance(tool_or_spec, dict):
            definition = tool_or_spec
            timeout_ms = definition.get("timeoutMs", definition.get("timeout_ms"))
            if timeout_ms is not None and (not isinstance(timeout_ms, (int, float)) or timeout_ms <= 0):
                raise ValueError('tool "%s" timeoutMs must be a positive finite number' % definition.get("name", ""))
            canonical = definition.get("output") is not None
            tool = Tool(
                definition.get("name") or spec_name or "",
                definition.get("description", description or ""),
                definition.get("parameters", parameters or {}),
                definition.get("execute") or definition.get("handler") or handler,
                definition.get("execution_mode", execution_mode),
                definition.get("presentCall") or definition.get("present_call") or present_call,
                definition.get("presentResult") or definition.get("present_result") or present_result,
                definition.get("output"),
                definition.get("finalizeContent") or definition.get("finalize_content"),
                timeout_ms,
                definition.get("isConcurrencySafe") or definition.get("is_concurrency_safe"),
                canonical,
                definition.get("projectContent") or definition.get("project_content"),
                validate_input=definition.get("validateInput") if canonical else None,
            )
        elif spec_name and (handler is not None or callable(tool_or_spec)):
            tool = Tool(spec_name, description or "", parameters or {},
                        handler or tool_or_spec, execution_mode, present_call, present_result)
        else:
            raise ValueError("Invalid tool registration spec: %r, name=%r" % (tool_or_spec, name))
        self._validate_definition(tool)
        return self._insert(tool, registration_options)

    def register(self, definition: Any = None, *legacy_args: Any, **kwargs: Any) -> Callable[[], None]:
        """Canonical definitions plus the historical keyword-based adapter."""
        if (len(legacy_args) == 1 and isinstance(legacy_args[0], dict)
                and isinstance(definition, dict) and definition.get("output") is not None
                and not kwargs):
            return self.register_canonical(definition, legacy_args[0])
        if legacy_args:
            return self.register_legacy(definition, *legacy_args, **kwargs)
        if kwargs or isinstance(definition, Tool):
            kwargs.setdefault("execution_mode", "exclusive")
            return self.register_tool(*(() if definition is None else (definition,)), **kwargs)
        return self.register_canonical(definition)

    def register_canonical(self, definition: Dict[str, Any], options: Optional[Dict[str, Any]] = None) -> Callable[[], None]:
        if not isinstance(definition, dict) or definition.get("output") is None:
            name = definition.get("name", "") if isinstance(definition, dict) else ""
            raise TypeError('tool "%s" must declare output { schema, render, presentationMeta? }' % name)
        return self._register(definition, registration_options=options)

    def register_legacy(
        self,
        tool_or_spec: Union[Tool, Dict[str, Any], str, None] = None,
        description: Optional[str] = None,
        parameters: Optional[Dict[str, Any]] = None,
        handler: Optional[Callable[..., Any]] = None,
        execution_mode: str = "parallel",
        present_call: Optional[Callable[[Dict[str, Any]], Any]] = None,
        present_result: Optional[Callable[[Any], Any]] = None,
        name: Optional[str] = None,
    ) -> Callable[[], None]:
        return self._register(
            tool_or_spec, description, parameters, handler, execution_mode,
            present_call, present_result, name)

    def _validate_definition(self, tool: Tool) -> None:
        if not tool.name or not callable(tool.handler):
            raise ValueError("tool name and handler are required")
        if not isinstance(tool.parameters, dict):
            raise TypeError('tool "%s" parameters must be a JSON schema object' % tool.name)
        if tool.canonical:
            output = tool.output
            if (not isinstance(output, dict) or not isinstance(output.get("schema"), dict)
                    or not callable(output.get("render"))
                    or (output.get("presentationMeta") is not None
                        and not callable(output.get("presentationMeta")))):
                raise TypeError('tool "%s" output must declare { schema, render, presentationMeta? }' % tool.name)
            if tool._validate_input is None:
                _assert_supported_schema(tool.parameters, "parameters")
            else:
                if not callable(tool._validate_input) or tool.parameters.get("type") != "object":
                    raise TypeError('tool "%s" validateInput requires a callable and object parameters' % tool.name)
                tool.parameters = _json_snapshot(tool.parameters)
            _assert_supported_schema(output["schema"], "output.schema")
        if tool.timeout_ms is not None and (
                isinstance(tool.timeout_ms, bool)
                or not isinstance(tool.timeout_ms, (int, float))
                or not math.isfinite(tool.timeout_ms)
                or tool.timeout_ms <= 0):
            raise ValueError('tool "%s" timeoutMs must be a positive finite number' % tool.name)

    def _insert(self, tool: Tool, options: Optional[Dict[str, Any]] = None) -> Callable[[], None]:
        if tool.name == RUN_CODE_NAME:
            raise ValueError('tool name "%s" is reserved for the Code Mode presentation transport and cannot be registered or shadowed' % RUN_CODE_NAME)
        owner_ctx = self._current_scope_context()
        layer = self._layer_for(owner_ctx, create=True)
        assert layer is not None
        if tool.name in layer.tools:
            suffix = "" if owner_ctx is None else " in this scope"
            raise ValueError('tool "%s" is already registered%s' % (tool.name, suffix))
        registration = {"when": (options or {}).get("when")}

        def disposer() -> None:
            if layer.registrations.get(tool.name) is registration:
                del layer.tools[tool.name]
                layer.registrations.pop(tool.name, None)
                if owner_ctx is not None and not layer.tools and not layer.restrictions and not layer.guards and layer.mode is None:
                    self._scoped_layers.pop(owner_ctx, None)
                self.ctx.emit("tools/change")

        def lifecycle():
            layer.tools[tool.name] = tool
            layer.registrations[tool.name] = registration
            yield disposer
            self.ctx.emit("tools/change")
        return self.ctx.effect(lifecycle, label="tools.register()")

    def register_tool(self, *args: Any, **kwargs: Any) -> Callable[[], None]:
        classifier = kwargs.pop("is_concurrency_safe", None)
        if classifier is not None and not args:
            definition = dict(kwargs)
            definition["isConcurrencySafe"] = classifier
            return self.register_legacy(definition)
        return self.register_legacy(*args, **kwargs)

    def get_tool(self, name: str, scope: Any = None, tool_set: Any = None) -> Optional[Tool]:
        return (self._view(scope)["visible"] if tool_set is None else tool_set.view(scope)).get(name)

    def get(self, name: str, scope: Any = None, tool_set: Any = None) -> Optional[Tool]:
        return self.get_tool(name, scope, tool_set)

    def executable(self, name: str, scope: Any = None, tool_set: Any = None) -> Optional[Tool]:
        if tool_set is not None:
            return tool_set.view(scope).get(name)
        view = self._view(scope)
        registration = view["registrations"].get(name)
        if registration is not None and registration["when"] is not None:
            return None
        return view["visible"].get(name)

    async def resolve(self, context: Any) -> ResolvedToolSet:
        def field(name: str) -> Any:
            return context.get(name) if isinstance(context, dict) else getattr(context, name)
        agent, signal = field("agent"), field("signal")
        signal.throwIfAborted()
        view = self._view(agent)
        admitted = {}
        for name, definition in view["visible"].items():
            registration = view["registrations"].get(name)
            condition = registration["when"] if registration is not None else None
            try:
                enabled = True if condition is None else condition(context)
                if inspect.isawaitable(enabled):
                    enabled = await enabled
            except Exception as cause:
                signal.throwIfAborted()
                raise ToolActivationError(name, cause)
            signal.throwIfAborted()
            if enabled:
                admitted[name] = definition
        return ResolvedToolSet(self, agent, view, admitted)

    def definitions(self, scope: Any = None, tool_set: Any = None) -> List[Tool]:
        return list((self._view(scope)["visible"] if tool_set is None else tool_set.view(scope)).values())

    def has_tool(self, name: str, scope: Any = None) -> bool:
        return self.get_tool(name, scope) is not None

    def has(self, name: str, scope: Any = None) -> bool:
        return self.has_tool(name, scope)

    def list_tools(self, scope: Any = None) -> List[Tool]:
        return list(self._view(scope)["visible"].values())

    def schemas(self, scope: Optional[Any] = None, tool_set: Any = None) -> List[Dict[str, Any]]:
        mode = self._mode_for(scope)
        if mode != "native":
            self._require_code_runtime(mode)
        projected = []
        for tool in self.definitions(scope, tool_set):
            try:
                parameters = _json_snapshot(tool.parameters)
            except Exception:
                raise TypeError('tool "%s" parameters must be lossless JSON before schema projection' % tool.name)
            projected.append({"name": tool.name, "description": tool.description,
                              "parameters": parameters})
        if mode == "code":
            return [schema for schema in projected if schema["name"] == RUN_CODE_NAME]
        return projected

    def get_tool_definitions(self) -> List[Dict[str, Any]]:
        return [tool.to_schema() for tool in self._tools.values()]

    def get_schemas(self) -> List[Dict[str, Any]]:
        return self.get_tool_definitions()

    def get_tools(self) -> List[Dict[str, Any]]:
        return self.schemas()

    def execution_mode(self, exec_input: Union[ToolExecutionInput, Dict[str, Any], str], arguments: Any = None) -> Any:
        if isinstance(exec_input, str):
            return self.execution_mode({"name": exec_input, "arguments": arguments or {}})["kind"]
        name = exec_input.name if isinstance(exec_input, ToolExecutionInput) else exec_input.get("name", "")
        arguments = exec_input.arguments if isinstance(exec_input, ToolExecutionInput) else exec_input.get("arguments", {})
        agent = exec_input.agent if isinstance(exec_input, ToolExecutionInput) else exec_input.get("agent")
        tool_set = exec_input.toolSet if isinstance(exec_input, ToolExecutionInput) else exec_input.get("toolSet")
        tool = self.executable(name, agent, tool_set)
        nested = exec_input.parent is not None if isinstance(exec_input, ToolExecutionInput) else exec_input.get('parent') is not None
        if tool is None or self._execution_rejection(name, nested, agent) is not None:
            return {"kind": "exclusive"}
        if tool.concurrency_classifier is not None:
            if self.contract_version < 4 and tool.validate_arguments(arguments):
                return {"kind": "exclusive"}
            try:
                return {"kind": "parallel" if tool.concurrency_classifier(arguments) is True else "exclusive"}
            except Exception:
                return {"kind": "exclusive"}
        return {"kind": tool.execution_mode if not tool.canonical else "exclusive"}

    def restrict(self, restriction: Dict[str, Any]) -> Callable[[], None]:
        owner_ctx = self._current_scope_context()
        if owner_ctx is None:
            raise RuntimeError("tools.restrict() requires a scoped context")
        allow = restriction.get("allow")
        deny = restriction.get("deny")
        if allow is None and deny is None:
            raise ValueError("tools.restrict({}) is a no-op")
        names = list(allow or []) + list(deny or [])
        if RUN_CODE_NAME in names:
            raise ValueError('tools.restrict() cannot name reserved Code Mode presentation transport "%s"' % RUN_CODE_NAME)
        known = self._view(owner_ctx)["restrictable"]
        unknown = [name for name in names if name not in known]
        if unknown:
            raise ValueError("tools.restrict() names unknown global tool%s %s" % (
                "s" if len(unknown) != 1 else "", ", ".join('"%s"' % name for name in unknown)))
        layer = self._layer_for(owner_ctx, create=True)
        assert layer is not None
        compiled = {"allow": set(allow) if allow is not None else None,
                    "deny": set(deny) if deny is not None else None}
        layer.restrictions.append(compiled)
        active = True

        def dispose() -> None:
            nonlocal active
            if not active:
                return
            active = False
            if compiled in layer.restrictions:
                layer.restrictions.remove(compiled)
            self.ctx.emit("tools/change")

        self.ctx.emit("tools/change")
        self._register_owned_cleanup(self.ctx, dispose, "tools.restrict()")
        return dispose

    def guard(self, callback: Callable[[ToolRunContext], Optional[Union[str, Dict[str, Any]]]]) -> Callable[[], None]:
        owner_ctx = self._current_scope_context()
        layer = self._layer_for(owner_ctx, create=True)
        assert layer is not None
        layer.guards.append(callback)
        active = True

        def dispose() -> None:
            nonlocal active
            if not active:
                return
            active = False
            if callback in layer.guards:
                layer.guards.remove(callback)

        self._register_owned_cleanup(self.ctx, dispose, "tools.guard()")
        return dispose

    def _guard_reason(self, exec_input: ToolRunContext) -> Optional[Union[str, Dict[str, Any]]]:
        for callback in self._global_layer.guards:
            reason = callback(exec_input)
            if reason is not None:
                return reason
        for scope_ctx in self._scope_chain(exec_input.agent):
            layer = self._layer_for(scope_ctx)
            if layer is None:
                continue
            for callback in layer.guards:
                reason = callback(exec_input)
                if reason is not None:
                    return reason
        return None

    def present_as(self, mode: str) -> Callable[[], None]:
        if mode == "ptc":
            mode = "code"
        if mode not in ("native", "code", "both"):
            raise ValueError("tools presentation mode must be native, code, or both")
        owner_ctx = self._current_scope_context()
        if owner_ctx is None:
            raise RuntimeError("tools.presentAs() requires a scoped context")
        layer = self._layer_for(owner_ctx, create=True)
        assert layer is not None
        if layer.mode is not None:
            raise RuntimeError('tools.presentAs("%s") conflicts with "%s" already declared for this scope' % (mode, layer.mode))
        layer.mode = mode
        prompt_disposers: List[Callable[[], None]] = []
        if mode != "native":
            system_prompt = self._optional_service("systemPrompt")
            try:
                prompt_disposers = self._mount_code_prompt_sections(system_prompt)
            except Exception:
                layer.mode = None
                for prompt_disposer in reversed(prompt_disposers):
                    prompt_disposer()
                raise
        active = True

        def dispose() -> None:
            nonlocal active
            if not active:
                return
            active = False
            for prompt_disposer in reversed(prompt_disposers):
                prompt_disposer()
            if layer.mode == mode:
                layer.mode = None
            self.ctx.emit("tools/change")

        self.ctx.emit("tools/change")
        self._register_owned_cleanup(self.ctx, dispose, "tools.presentAs()")
        return dispose

    def presentAs(self, mode: str) -> Callable[[], None]:
        return self.present_as(mode)

    def _carrier(self, exec_input: ToolExecutionInput) -> Any:
        agent_ctx = getattr(exec_input.agent, "ctx", None)
        return agent_ctx if agent_ctx is not None else self.ctx

    def _execution_rejection(self, name: str, nested: bool, scope: Any = None) -> Optional[BaseException]:
        if not nested and name != RUN_CODE_NAME and self._mode_for(scope) == 'code':
            return ToolNotFoundError(name,
                "only `run_code` is callable directly - call `%s` from inside a `run_code` program instead" % name)
        return None

    def _execution_definition(self, exec_input: ToolExecutionInput) -> Optional[Tool]:
        tool = self.executable(exec_input.name, exec_input.agent, exec_input.toolSet)
        if tool is not None and self._execution_rejection(exec_input.name, exec_input.parent is not None, exec_input.agent) is None:
            return tool
        return None

    async def prepare(self, exec_input: ToolExecutionInput) -> Dict[str, Any]:
        visible = self.executable(exec_input.name, exec_input.agent, exec_input.toolSet)
        rejection = None if visible is None else self._execution_rejection(
            exec_input.name, exec_input.parent is not None, exec_input.agent)
        captured_finalizer = visible.finalize_content if visible is not None else None
        if rejection is not None and not self._is_aborted(exec_input.signal):
            captured_finalizer = None
        try:
            exec_ctx = ToolRunContext(exec_input)
            exec_ctx._finalizer = captured_finalizer
            exec_ctx._projector = visible.project_content if visible is not None and rejection is None else None
        except Exception as error:
            fallback = ToolRunContext(ToolExecutionInput(
                exec_input.call_id, exec_input.name, {}, agent=exec_input.agent,
                signal=exec_input.signal, session=exec_input.session,
                root_call_id=exec_input.root_call_id, parent=exec_input.parent,
                metadata=exec_input.metadata, toolSet=exec_input.toolSet, schema=exec_input.schema))
            fallback._finalizer = captured_finalizer
            return {"kind": "final-result", "exec": fallback, "result": _error_result(error)}
        try:
            if self._is_aborted(exec_ctx._caller_signal):
                result = self._aborted_before_result()
                exec_ctx._prepared_kind = "final-result"
                exec_ctx._prepared_result = result
                return {"kind": "final-result", "exec": exec_ctx, "result": result}
            if rejection is not None:
                result = _error_result(rejection)
                exec_ctx._prepared_kind = "final-result"
                exec_ctx._prepared_result = result
                exec_ctx._finalizer = None
                return {"kind": "final-result", "exec": exec_ctx, "result": result}
            decision = await self._carrier(exec_ctx).waterfall(
                "tools/pre-execute", exec_ctx, lambda *_args: {"kind": "allow"})
            if not isinstance(decision, dict):
                raise TypeError("tools/pre-execute must return a decision")
            kind = decision.get("kind")
            if kind in ("skip", "abort"):
                raw = decision.get("result", [])
                result = (ToolExecutionResult(raw) if isinstance(raw, list)
                          else ToolExecutionResult.from_raw(raw))
                exec_ctx._prepared_kind = "final-result"
                exec_ctx._prepared_result = result
                return {"kind": "final-result", "exec": exec_ctx, "result": result}
            if kind == "allow" and "arguments" in decision and self.contract_version < 4:
                object.__setattr__(exec_ctx, "arguments", _deep_freeze(_json_snapshot(decision["arguments"])))
            if kind == "ask":
                decision = await self._resolve_ask(exec_ctx, decision)
                kind = "deny"
                if decision.get("kind") == "allow":
                    kind = "allow"
                if exec_ctx._approval_cancelled and self._is_aborted(exec_ctx._caller_signal):
                    result = self._aborted_before_result()
                    exec_ctx._prepared_kind = "post-result"
                    exec_ctx._prepared_result = result
                    return {"kind": "post-result", "exec": exec_ctx, "result": result}
            if kind == "cancel" and self.contract_version >= 4:
                result = self._aborted_before_result()
                exec_ctx._prepared_kind = "post-result"
                exec_ctx._prepared_result = result
                return {"kind": "post-result", "exec": exec_ctx, "result": result}
            if kind == "deny":
                reason = decision.get("reason")
                if reason is None or (self.contract_version < 4 and not reason):
                    reason = "tool call denied"
                failure = {"message": reason}
                if self.contract_version >= 4 and decision.get("info") is not None:
                    failure["info"] = decision["info"]
                result = ToolExecutionResult([{"type": "text", "text": "Error: %s" % reason}],
                                             is_error=True, error=failure)
                exec_ctx._prepared_kind = "post-result"
                exec_ctx._prepared_result = result
                return {"kind": "post-result", "exec": exec_ctx, "result": result}
            if kind != "allow":
                raise TypeError("unknown tools/pre-execute decision %r" % kind)
            guard_reason = self._guard_reason(exec_ctx)
            if guard_reason is not None:
                failure = {"message": guard_reason}
                if self.contract_version >= 4 and isinstance(guard_reason, dict):
                    failure = {"message": guard_reason["reason"]}
                    if guard_reason.get("info") is not None:
                        failure["info"] = guard_reason["info"]
                    guard_reason = guard_reason["reason"]
                result = ToolExecutionResult(
                    [{"type": "text", "text": "Error: %s" % guard_reason}],
                    is_error=True, error=failure)
                exec_ctx._prepared_kind = "post-result"
                exec_ctx._prepared_result = result
                return {"kind": "post-result", "exec": exec_ctx, "result": result}
            if self._is_aborted(exec_ctx.signal):
                result = self._aborted_before_result()
                exec_ctx._prepared_kind = "post-result"
                exec_ctx._prepared_result = result
                return {"kind": "post-result", "exec": exec_ctx, "result": result}
            return {"kind": "dispatch", "exec": exec_ctx}
        except Exception as error:
            result = _error_result(error)
            exec_ctx._prepared_kind = "final-result"
            exec_ctx._prepared_result = result
            return {"kind": "final-result", "exec": exec_ctx, "result": result}

    async def dispatch(self, exec_input: ToolRunContext) -> Dict[str, Any]:
        if exec_input._prepared_result is not None:
            return {"kind": exec_input._prepared_kind, "result": exec_input._prepared_result}
        try:
            result = await self._carrier(exec_input).waterfall(
                "tools/execute", exec_input, lambda *_args: self._dispatch_body(exec_input))
            normalized = self._normalize_dispatch_result(exec_input, result)
            normalized = self._copy_result(
                normalized,
                additional_contexts=(list(exec_input._additional_contexts)
                                     + list(normalized.additional_contexts)),
                concludes_turn=(exec_input._concludes_turn and not normalized.is_error)
                or normalized.concludes_turn,
            )
            if self._is_aborted(exec_input._caller_signal) and not normalized.is_error:
                normalized = (self._aborted_result(normalized) if exec_input._body_invoked
                              else self._aborted_before_result())
            return {"kind": "post-result", "result": normalized.freeze()}
        except Exception as error:
            return {"kind": "final-result", "result": _error_result(error)}

    async def _dispatch_body(self, exec_input: ToolRunContext) -> ToolExecutionResult:
        wrapper_signal = exec_input.signal
        fused_signal = (exec_input._caller_signal if wrapper_signal is exec_input._caller_signal
                        else _FusedSignal(exec_input._caller_signal, wrapper_signal))
        if self._is_aborted(fused_signal):
            if isinstance(fused_signal, _FusedSignal):
                fused_signal.dispose()
            return self._aborted_before_result()
        exec_input.signal = fused_signal
        tool = self._execution_definition(exec_input)
        if tool is None:
            if isinstance(fused_signal, _FusedSignal):
                fused_signal.dispose()
            exec_input.signal = wrapper_signal
            return _error_result(ToolNotFoundError(exec_input.name))
        try:
            try:
                exec_input._body_invoked = True
                raw = await tool.execute(exec_input.arguments, exec_input, self.ctx)
            except Exception as error:
                result = _error_result(error)
                if self.contract_version >= 4 and self._is_aborted(fused_signal):
                    thrown = error.value if isinstance(error, ThrownValueError) else error
                    if not isinstance(thrown, HarnessError) and (thrown is getattr(fused_signal, 'reason', None)
                            or isinstance(thrown, BaseException) and getattr(thrown, 'name', type(thrown).__name__) == 'AbortError'):
                        result = self._copy_result(result, error=dict(message=result.error['message'],
                            info=dict(name='AbortError', code=TOOL_ABORTED)))
                return result.freeze()
            try:
                if tool.output is None:
                    return ToolExecutionResult.from_raw(raw).freeze()
                value = _json_snapshot(raw)
                violations = _schema_violations(value, tool.output.get("schema", {}), "value")
                if violations:
                    raise ToolOutputError(tool.name, violations)
                content = _json_snapshot(tool.output["render"](exec_input.arguments, value))
                meta = _MISSING_META
                projector = tool.output.get("presentationMeta")
                if projector is not None and (exec_input.parent is None or self.contract_version >= 4):
                    meta = _json_snapshot(projector(exec_input.arguments, value))
                result = ToolExecutionResult(content=content, value=value, meta=meta)
                result._execution_token = exec_input.token
                result = self._aborted_result(result) if self._is_aborted(fused_signal) else result
                return result.freeze()
            except Exception as error:
                if not isinstance(error, ToolOutputError):
                    error = ToolOutputError(
                        tool.name, ["output projection failed: %s" % _error_message(error)])
                return _error_result(error).freeze()
        finally:
            if isinstance(fused_signal, _FusedSignal):
                fused_signal.dispose()
            exec_input.signal = wrapper_signal

    def _normalize_dispatch_result(self, exec_input: ToolRunContext, raw: Any) -> ToolExecutionResult:
        result = ToolExecutionResult.from_raw(raw)
        if getattr(result, "_execution_token", None) is exec_input.token:
            return result
        if result.is_error:
            return result
        tool = self._execution_definition(exec_input)
        if tool is None:
            return _error_result(ToolNotFoundError(exec_input.name))
        if not tool.canonical:
            return result
        try:
            value = _json_snapshot(result.value)
            violations = _schema_violations(value, tool.output.get("schema", {}), "value")
            if violations:
                raise ToolOutputError(tool.name, violations)
            content = _json_snapshot(tool.output["render"](exec_input.arguments, value))
            meta = _MISSING_META
            projector = tool.output.get("presentationMeta")
            if projector is not None and (exec_input.parent is None or self.contract_version >= 4):
                meta = _json_snapshot(projector(exec_input.arguments, value))
            normalized = ToolExecutionResult(content, value=value, meta=meta,
                                               additional_contexts=result.additional_contexts,
                                               concludes_turn=result.concludes_turn)
            return normalized
        except Exception as error:
            if not isinstance(error, ToolOutputError):
                error = ToolOutputError(tool.name, ["output projection failed: %s" % _error_message(error)])
            return _error_result(error)

    @staticmethod
    def _copy_result(result: ToolExecutionResult, **changes: Any) -> ToolExecutionResult:
        values = {
            "content": result.content,
            "is_error": result.is_error,
            "error": result.error,
            "meta": result.meta if result._meta_present else _MISSING_META,
            "concludes_turn": result.concludes_turn,
            "additional_contexts": result.additional_contexts,
            "value": result.value,
        }
        values.update(changes)
        return ToolExecutionResult(**values)

    async def _resolve_ask(self, exec_input: ToolRunContext,
                           decision: Dict[str, Any]) -> Dict[str, Any]:
        if self.contract_version >= 4:
            return await self._resolve_current_ask(exec_input, decision)
        approval = self._optional_service("approval")
        if approval is None:
            return {"kind": "deny", "reason": decision.get("reason") or "tool call requires approval"}
        if exec_input.agent is None:
            return {"kind": "deny", "reason": 'tool "%s" requires approval, but the call has no agent to route it through' % exec_input.name}
        request = {"agent": exec_input.agent, "toolName": exec_input.name,
                   "callId": exec_input.call_id, "signal": exec_input.signal}
        if decision.get("reason") is not None:
            request["reason"] = decision["reason"]
        if hasattr(approval, "request"):
            outcome = approval.request(request)
            outcome = await outcome if inspect.isawaitable(outcome) else outcome
            if outcome == "allowed-once":
                return {"kind": "allow"}
            if outcome == "rejected":
                return {"kind": "deny", "reason": 'the user rejected tool "%s"' % exec_input.name}
            if outcome == "cancelled":
                exec_input._approval_cancelled = True
                return {"kind": "deny", "reason": 'approval for tool "%s" was cancelled' % exec_input.name}
            return {"kind": "deny", "reason": 'tool "%s" requires approval, but no approval channel is available' % exec_input.name}
        if hasattr(approval, "request_approval"):
            allowed = approval.request_approval(exec_input.name, request)
            allowed = await allowed if inspect.isawaitable(allowed) else allowed
            return {"kind": "allow"} if allowed else {"kind": "deny", "reason": decision.get("reason") or "tool call requires approval"}
        return {"kind": "deny", "reason": decision.get("reason") or "tool call requires approval"}

    async def _resolve_current_ask(self, execution, ask):
        def deny(reason, code):
            return dict(kind='deny', reason=reason, info=dict(name='ApprovalError', code=code))
        approval = self._optional_service('approval')
        if approval is None:
            reason = ask.get('reason')
            return deny('tool "%s" requires approval (not yet supported)' % execution.name if reason is None else reason, 'APPROVAL_UNAVAILABLE')
        if execution.agent is None:
            return deny('tool "%s" requires approval, but the call has no agent to route it through' % execution.name, 'APPROVAL_UNAVAILABLE')
        request = dict(agent=execution.agent, toolName=execution.name, callId=execution.callId, signal=execution.signal)
        for key in ('reason', 'displayReason'):
            if key in ask:
                request[key] = ask[key]
        outcome = approval.request(request)
        if inspect.isawaitable(outcome):
            outcome = await outcome
        if outcome == 'allowed-once':
            return dict(kind='allow')
        if outcome == 'rejected':
            return deny('the user rejected tool "%s"' % execution.name, 'APPROVAL_REJECTED')
        if outcome == 'cancelled':
            execution._approval_cancelled = True
            return deny('approval for tool "%s" was cancelled' % execution.name, 'APPROVAL_CANCELLED')
        if outcome == 'unavailable':
            return deny('tool "%s" requires approval, but no approval channel is available' % execution.name, 'APPROVAL_UNAVAILABLE')
        raise RuntimeError('unreachable variant in ApprovalOutcome: ' + stringify_json(outcome))

    async def finalize(self, exec_input: ToolRunContext,
                       result: ToolExecutionResult) -> ToolExecutionResult:
        try:
            result.freeze()
            projector = exec_input._projector
            exec_input._projector = None
            if projector is not None:
                content = projector(exec_input, result)
                if content is not None:
                    result = self._copy_result(result, content=_json_snapshot(content)).freeze()
            decision = await self._carrier(exec_input).waterfall(
                "tools/post-execute", exec_input, result,
                lambda *_args: {"kind": "accept"})
            result = self._apply_post_decision(exec_input, result, decision)
            if self._is_aborted(exec_input._caller_signal) and not result.is_error:
                result = self._aborted_result(result)
        except Exception as error:
            result = _error_result(error)
        return self.finish(exec_input, result)

    def _apply_post_decision(self, exec_input: ToolRunContext,
                             result: ToolExecutionResult, decision: Any) -> ToolExecutionResult:
        if not isinstance(decision, dict):
            raise TypeError("tools/post-execute must return a decision")
        contexts = _decision_contexts(decision)
        if decision.get("kind") == "block":
            feedback = decision.get("feedback", [])
            message = "\n".join(block.get("text", "[%s content]" % block.get("type", "unknown"))
                                for block in feedback if isinstance(block, dict))
            message = message or "tool result blocked by post-execute policy"
            return ToolExecutionResult(feedback, is_error=True, error={"message": message},
                                       additional_contexts=contexts)
        if decision.get("kind") != "accept":
            raise TypeError("unknown tools/post-execute decision %r" % decision.get("kind"))
        if "content" in decision and "value" in decision:
            raise TypeError("tools/post-execute accept decision cannot replace both value and content")
        if "value" in decision:
            if result.is_error:
                raise TypeError("tools/post-execute cannot replace the value of a failed result")
            tool = self._execution_definition(exec_input)
            if tool is None:
                raise ToolNotFoundError(exec_input.name)
            if tool.output is None:
                result = ToolExecutionResult.from_raw(decision["value"])
            else:
                try:
                    value = _json_snapshot(decision["value"])
                    violations = _schema_violations(value, tool.output.get("schema", {}), "value")
                    if violations:
                        raise ToolOutputError(tool.name, violations)
                    content = _json_snapshot(tool.output["render"](exec_input.arguments, value))
                    meta = _MISSING_META
                    projector = tool.output.get("presentationMeta")
                    if projector is not None and (exec_input.parent is None or self.contract_version >= 4):
                        meta = _json_snapshot(projector(exec_input.arguments, value))
                    result = ToolExecutionResult(
                        content, value=value, meta=meta,
                        additional_contexts=result.additional_contexts,
                        concludes_turn=result.concludes_turn)
                except Exception as error:
                    if isinstance(error, ToolOutputError):
                        raise
                    raise ToolOutputError(
                        tool.name, ["output projection failed: %s" % _error_message(error)])
        elif "content" in decision:
            result = self._copy_result(result, content=_json_snapshot(decision["content"]))
        return self._copy_result(
            result, additional_contexts=list(result.additional_contexts) + contexts)

    def finish(self, exec_input: ToolRunContext,
               result: ToolExecutionResult) -> ToolExecutionResult:
        result = self._copy_result(result)
        finalizer = exec_input._finalizer
        try:
            result.content = _json_snapshot(result.content)
            if result.meta is not None:
                result.meta = _json_snapshot(result.meta)
            result.additional_contexts = _json_snapshot(result.additional_contexts)
        except Exception as error:
            result = _error_result(error)
        if finalizer is not None:
            try:
                finalizer_result = self._copy_result(result).freeze()
                content = finalizer(exec_input, finalizer_result)
                if content is not None:
                    result = self._copy_result(result, content=_json_snapshot(content))
            except Exception as error:
                result = _error_result(error)
        try:
            result.content = _json_snapshot(result.content)
            if result.meta is not None:
                result.meta = _json_snapshot(result.meta)
            result.additional_contexts = _json_snapshot(result.additional_contexts)
        except Exception as error:
            result = _error_result(error)
        result.freeze()
        if self.contract_version >= 4:
            exec_input._finished = True
        self._notify_result(exec_input, result)
        return result

    def _notify_result(self, exec_input: ToolRunContext, result: ToolExecutionResult) -> None:
        carrier = self._carrier(exec_input)
        try:
            callbacks = carrier.events._dispatch_hooks(
                "emit", "tools/result", carrier, [exec_input, result])
        except Exception:
            callbacks = []
        logger = self._optional_service("logger")

        def report(error: BaseException) -> None:
            if logger is not None and hasattr(logger, "warn"):
                logger.warn('tool "%s" (%s): tools/result observer failed: %s' %
                            (exec_input.name, exec_input.call_id, _error_message(error)))

        def settled(done: asyncio.Future) -> None:
            if done.cancelled():
                return
            error = done.exception()
            if error is not None:
                report(error)

        for callback in callbacks:
            try:
                returned = callback(exec_input, result)
                if inspect.isawaitable(returned):
                    task = asyncio.ensure_future(returned)
                    task.add_done_callback(settled)
            except Exception as error:
                report(error)

    async def execute(self, exec_input: ToolExecutionInput) -> ToolExecutionResult:
        if isinstance(exec_input, dict):
            if "calls" in exec_input:
                executor = self._select_executor(exec_input.get("agent"))
                result = executor.execute(exec_input)
                return await result if inspect.isawaitable(result) else result
            # Preserve the harness's public dictionary invocation adapter.
            raw = dict(exec_input)
            raw.setdefault("call_id", raw.pop("callId", ""))
            raw.setdefault("signal", None)
            exec_input = ToolExecutionInput(**raw)
        prepared = await self.prepare(exec_input)
        if prepared["kind"] == "dispatch":
            dispatched = await self.dispatch(prepared["exec"])
            if dispatched["kind"] == "post-result":
                return await self.finalize(prepared["exec"], dispatched["result"])
            return self.finish(prepared["exec"], dispatched["result"])
        if prepared["kind"] == "post-result":
            return await self.finalize(prepared["exec"], prepared["result"])
        return self.finish(prepared["exec"], prepared["result"])

    async def execute_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        result = await self.execute(ToolExecutionInput(
            "call-%s" % tool_name, tool_name, arguments, signal=asyncio.Event()))
        return "".join(block.get("text", "") for block in result.content
                       if isinstance(block, dict) and block.get("type") == "text")

    @staticmethod
    def _is_aborted(signal: Any) -> bool:
        if signal is None:
            return False
        checker = getattr(signal, "is_set", None)
        return bool(checker()) if callable(checker) else bool(getattr(signal, "aborted", False))

    @staticmethod
    def _aborted_before_result() -> ToolExecutionResult:
        message = "tool call aborted before dispatch"
        return ToolExecutionResult(
            [{"type": "text", "text": "Error: %s" % message}], is_error=True,
            error={"message": message,
                   "info": {"name": "AbortError", "code": TOOL_ABORTED_BEFORE_DISPATCH}})

    @staticmethod
    def _aborted_result(prior: Optional[ToolExecutionResult] = None) -> ToolExecutionResult:
        message = "tool call aborted"
        return ToolExecutionResult(
            [{"type": "text", "text": "Error: %s" % message}], is_error=True,
            error={"message": message,
                   "info": {"name": "AbortError", "code": TOOL_ABORTED}},
            additional_contexts=list(prior.additional_contexts) if prior is not None else [])


class ToolsPlugin(Plugin):
    id = "tools"
    name = "@deepseek-ai/dsh-tools"
    inject = ["systemPrompt"]

    def apply(self, ctx: Any) -> None:
        ctx.provide("tools", ToolsService(ctx, config=self.config))


class CurrentToolsPlugin(ToolsPlugin):
    # Validate before activation, including Loader/schema consumers.  The
    # constructor check also protects direct ToolsService callers.
    Config = Schema.object({
        "mode": Schema.never().description(
            "Removed. Mount a native or PTC tool executor instead."),
        "maxParallelSubCalls": Schema.never().description(
            "Moved to the PTC tool executor configuration."),
    })

    def apply(self, ctx: Any) -> None:
        ctx.provide("tools", ToolsService(ctx, config=self.config, contract_version=4))


ToolRegistry = ToolsService

__all__ = [
    "JsonSchemaError", "assert_supported_json_schema", "assert_object_json_schema",
    "validate_json_schema_value", "assertSupportedJsonSchema", "assertObjectJsonSchema", "validateJsonSchemaValue",
    "RUN_CODE_NAME", "TOOL_ABORTED", "TOOL_ABORTED_BEFORE_DISPATCH",
    "TOOL_RUNTIME_SCHEDULER", "TOOL_NOT_FOUND", "TOOL_ARGS_INVALID",
    "CodeRunFailedError", "Tool", "ToolArgsError", "ToolExecutionInput",
    "ToolExecutionResult", "ToolNotFoundError", "ToolOutputError", "ToolRegistry",
    "ToolActivationError", "ResolvedToolSet",
    "ToolExecutorUnavailableError", "CurrentToolsPlugin",
    "ToolBatchExecutionError",
    "ToolRunContext", "ToolsPlugin", "ToolsService",
]


ToolRuntime = ToolsPlugin

def define_tool(
    name: str,
    description: str,
    parameters: Dict[str, Any],
    execute: Optional[Callable[..., Any]] = None,
    handler: Optional[Callable[..., Any]] = None,
    execution_mode: str = "exclusive",
    is_concurrency_safe: Optional[Callable[[Any], bool]] = None,
    present_call: Optional[Callable[[Dict[str, Any]], Any]] = None,
    present_result: Optional[Callable[[Any], Any]] = None,
) -> Tool:
    actual_handler = execute or handler
    if actual_handler is None:
        raise ValueError("define_tool requires an execute or handler callable")
    return Tool(
        name=name,
        description=description,
        parameters=parameters,
        handler=actual_handler,
        execution_mode=execution_mode,
        concurrency_classifier=is_concurrency_safe,
        present_call=present_call,
        present_result=present_result,
    )
