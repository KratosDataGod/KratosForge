"""Working out a notebook's code checks once per request, not once per caller.

Validate notebook (validate.check) runs compute_check three times on the same cells (itself, inside
proof.check, and inside run_plan's proof.check) and reads the dependency graph that the caller often
asked for too; an external tool's Validate notebook adds its own compute_check and proof.check. On a
notebook of 20,000 cells each of those is a second or more of parsing the same code again.

``shared()`` opens a scope in which a function decorated with ``@once`` gives the same arguments the
result it worked out first (a copy of it, so a caller that changes its result changes nobody else's;
pickled, which copies a dependency graph of 20,000 cells ten times faster than copy.deepcopy).
Outside a scope nothing is kept: the app's own calls see the notebook as it is on each call. A scope
is per thread (a context variable), and ends with the ``with``."""

from __future__ import annotations

import functools
import inspect
import json
import pickle
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, TypeVar

F = TypeVar("F", bound=Callable[..., Any])

_SCOPE: ContextVar[dict[Any, Any] | None] = ContextVar("check_cache", default=None)


@contextmanager
def shared() -> Iterator[None]:
    """Within it, each ``@once`` function works its result out once for the same arguments."""
    token = _SCOPE.set({}) if _SCOPE.get() is None else None
    try:
        yield
    finally:
        if token is not None:
            _SCOPE.reset(token)


def _runs_something(cells: Any) -> bool:
    """Whether any cell could run another notebook or a file (%run, notebook.run, runMultiple): only
    then does what follows them (the loader, the resources folder) change a check's result. Read as
    text, so a cell that only mentions "run" counts too, which costs a check worked out twice, never a
    wrong one."""
    return not isinstance(cells, list) or any(not isinstance(c, dict) or "run" in str(c.get("source") or "") for c in cells)


def _key(name: str, bound: inspect.BoundArguments, follows: tuple[str, ...]) -> Any:
    """The arguments as one hashable value, however they were passed. Cells and lakehouses are JSON; a
    loader (a bound method) is compared as itself, so two services' loaders never share a result.
    ``follows`` are the arguments that matter only when a cell runs something (_runs_something)."""
    bound.apply_defaults()
    args = dict(bound.arguments)
    if follows and not _runs_something(args.get("cells")):
        args = {k: v for k, v in args.items() if k not in follows}
    plain = {k: v for k, v in args.items() if not callable(v)}
    other = tuple((k, v) for k, v in args.items() if callable(v))
    return name, json.dumps(plain, sort_keys=True, default=repr), other


def once(fn: F | None = None, *, follows: tuple[str, ...] = ()) -> Any:
    """``@once``, or ``@once(follows=(...))`` naming the arguments that only matter when a cell runs
    another notebook or file (see _key)."""
    if fn is None:
        return functools.partial(once, follows=follows)
    signature = inspect.signature(fn)

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        scope = _SCOPE.get()
        if scope is None:
            return fn(*args, **kwargs)
        try:
            key = _key(fn.__qualname__, signature.bind(*args, **kwargs), follows)
            hash(key)
        except (TypeError, ValueError, RecursionError):  # arguments that can't be compared: worked out each time
            return fn(*args, **kwargs)
        if key in scope:
            return pickle.loads(scope[key])  # noqa: S301 - bytes this process pickled a moment ago, never read from outside
        result = fn(*args, **kwargs)
        try:
            scope[key] = pickle.dumps(result, pickle.HIGHEST_PROTOCOL)  # kept as it was, whatever this caller does to it
        except (pickle.PicklingError, TypeError, AttributeError, RecursionError):  # not kept: worked out again next time
            pass  # silent-ok: the next call works it out again, as without a scope
        return result
    return wrapper  # type: ignore[return-value]
