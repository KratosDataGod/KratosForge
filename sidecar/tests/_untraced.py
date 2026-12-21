"""What "runs with no trace hook" means in the debugger tests, also under ``pytest --cov``.

A coverage run puts its own tracer on every thread (and as the hook for new threads) before any test
runs. The kernel keeps that tracer and puts it back after a debugged cell (notebook.py), so a hook
that belongs to coverage.py counts as no hook here. Any other hook still left after a cell, such as
the debugger's own, fails the check as before.
"""

import sys

# Inline expressions for a cell to print: a cell may run in another process, which can't import this module.
_OUTER = ("(lambda t: t is None or type(t).__module__.startswith('coverage')"
          " or type(getattr(t, '__self__', None)).__module__.startswith('coverage'))")
NO_HOOK = f"{_OUTER}(sys.gettrace())"
NO_THREAD_HOOK = f"{_OUTER}(threading.gettrace())"


def no_hook(tracer=None) -> bool:
    """The same check in this process: ``tracer`` (by default this thread's) is none, or coverage.py's."""
    t = sys.gettrace() if tracer is None else tracer
    return t is None or type(t).__module__.startswith("coverage") or type(
        getattr(t, "__self__", None)).__module__.startswith("coverage")
