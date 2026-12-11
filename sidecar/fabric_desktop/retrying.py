"""Which errors are worth another try: the network, throttling, a busy table, a lost commit race,
Windows refusing a Delta log file another writer is renaming.

Everything else (a check that failed, bad config, a missing table, no permission) fails the same
way the next time, so the agent reports it instead of retrying it.
"""

from __future__ import annotations

import datetime as dt
import email.utils
import math
import random
import re
import time
from typing import Any, Callable, Mapping, TypeVar

# The one list of HTTP statuses worth another try. The Fabric client, the agent, the integrations API
# and the workload screens all read it, so they agree on what a passing outage is.
TRANSIENT_STATUS = {408, 429, 500, 502, 503, 504}

# The longest a server's Retry-After can make a client wait before one retry. A larger value (or an
# HTTP date hours away) is cut to this, so a misbehaving server can't stall the engine.
RETRY_AFTER_CAP = 60.0
# The shortest wait between tries, so "retry now" (0, or a date already past) never retries back to back.
RETRY_AFTER_FLOOR = 0.5

# Methods that are safe to send again after a 5xx or a dropped connection: they read and change nothing.
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

_DELTA_SECONDS = re.compile(r"\d+(\.\d+)?")


def retry_after(headers: Mapping[str, Any] | None, default: float, cap: float = RETRY_AFTER_CAP,
                now: dt.datetime | None = None) -> float:
    """How long to wait before another try, from a response's ``Retry-After`` header.

    The header is either delta-seconds ("120") or an HTTP date ("Wed, 21 Oct 2026 07:28:00 GMT",
    RFC 9110 10.2.3). A date already past means retry now. A missing, negative or unreadable
    value gives ``default``. The result is never less than RETRY_AFTER_FLOOR or more than ``cap``."""
    return max(RETRY_AFTER_FLOOR, _retry_after(headers, default, cap, now))


def _retry_after(headers: Mapping[str, Any] | None, default: float, cap: float,
                 now: dt.datetime | None) -> float:
    raw = headers.get("Retry-After") if headers is not None else None
    if raw is None:
        return min(default, cap)
    text = str(raw).strip()
    if _DELTA_SECONDS.fullmatch(text):
        wait = float(text)
        return min(wait, cap) if math.isfinite(wait) else min(default, cap)
    try:
        when = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError, OverflowError):
        return min(default, cap)
    if when is None:
        return min(default, cap)
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)  # HTTP dates are always GMT
    wait = (when - (now or dt.datetime.now(dt.timezone.utc))).total_seconds()
    return max(0.0, min(wait, cap))


def should_retry(method: str, status: int, safe: bool | None = None) -> bool:
    """Whether a response is worth sending again. 429 means the server refused the request unread,
    so any method can be repeated. Other transient statuses only for reads: a write that got a 5xx
    may have happened, and repeating it could create or change something twice. ``safe`` says a
    request is safe to repeat whatever its method (a read sent as POST, or a write the server
    makes once per call id); left out, the method decides."""
    if safe is None:
        safe = method.upper() in SAFE_METHODS
    return status == 429 or (safe and status in TRANSIENT_STATUS)


def send_with_retry(send: Callable[[], Any], method: str, sleep: Callable[[float], None] = time.sleep,
                    attempts: int = 5, default_wait: float = 2.0, safe: bool | None = None,
                    wait_cap: float = RETRY_AFTER_CAP, deadline: float | None = None,
                    clock: Callable[[], float] = time.monotonic, backoff: bool = False) -> Any:
    """Call ``send`` (one HTTP request) until it gets a response not worth repeating, at most
    ``attempts`` times, waiting as the server's ``Retry-After`` says (capped). A read is also repeated
    after a dropped connection or timeout; a write never is, since it may have reached the server.
    The last response is returned whatever its status; the caller decides what an error means.
    ``safe`` is as for should_retry. ``wait_cap`` caps each wait, for a caller that mustn't stall long.
    ``deadline`` (on ``clock``) is when trying again stops: a wait that would end at or after it isn't
    started, and the answer in hand is returned (or the error raised) instead. ``backoff`` doubles
    the wait after each answer without a Retry-After (``default_wait``, then twice that, ...), for a
    server that needs a moment after a publish rather than a steady knock."""
    import requests

    if safe is None:
        safe = method.upper() in SAFE_METHODS

    def no_time_for(wait: float) -> bool:
        return deadline is not None and clock() + wait >= deadline

    for attempt in range(attempts):
        last = attempt == attempts - 1
        try:
            resp = send()
        except (requests.ConnectionError, requests.Timeout):
            wait = min(default_wait * (2 ** attempt), wait_cap)
            if last or not safe or no_time_for(wait):
                raise
            sleep(wait)
            continue
        if last or not should_retry(method, resp.status_code, safe):
            return resp
        wait = retry_after(getattr(resp, "headers", None), default_wait * (2 ** attempt if backoff else 1),
                           cap=wait_cap)
        if no_time_for(wait):
            return resp
        close = getattr(resp, "close", None)
        if callable(close):
            close()  # a streamed response holds its connection until closed: let it go before waiting
        sleep(wait)
    raise AssertionError("unreachable")


R = TypeVar("R")


class PollTimedOut(Exception):
    """A long-running operation still unfinished at its deadline. ``last`` is the last thing fetched."""

    def __init__(self, last: Any):
        super().__init__("the operation didn't finish in time")
        self.last = last


def poll_until(fetch: Callable[[], tuple[R, Mapping[str, Any] | None]], finished: Callable[[R], bool],
               timeout: float, headers: Mapping[str, Any] | None, sleep: Callable[[float], None] = time.sleep,
               clock: Callable[[], float] = time.monotonic, default_wait: float = 2.0,
               cap: float = RETRY_AFTER_CAP) -> R:
    """Follow a long-running operation until ``finished`` says its state is final, and return that state.

    Before each look it waits as the last answer's ``Retry-After`` says (``headers``: first the answer
    that started the operation, then each ``fetch``'s), else ``default_wait``, capped at ``cap``.
    ``fetch`` makes one request and returns (state, its headers); it is never sent again within one
    look, so a failed look raises as it is. Once ``timeout`` seconds (on ``clock``) have passed and the
    state isn't final, PollTimedOut is raised with the last state: the operation may still finish."""
    deadline = clock() + timeout
    while True:
        sleep(retry_after(headers, default_wait, cap=cap))
        state, headers = fetch()
        if finished(state):
            return state
        if clock() > deadline:
            raise PollTimedOut(state)


# The statuses a remote engine call (Databricks SQL, Fabric Spark over Livy) tries again: throttled,
# or a gateway that briefly lost the service. A 500 is a real error there and is reported at once.
REMOTE_RETRY_STATUS = frozenset({429, 502, 503, 504})
REMOTE_ATTEMPTS = 4
REMOTE_WAIT_CAP = 30.0      # all waits for one call together, so a cell never hangs on a throttled API
_NAP = 0.25                 # waits are slept in slices this long, so a Cancel lands between them


def send_remote(send: Callable[[], Any], repeatable: bool, sleep: Callable[[float], None] = time.sleep,
                stopped: Callable[[], bool] = lambda: False, attempts: int = REMOTE_ATTEMPTS,
                base_wait: float = 1.0, total_cap: float = REMOTE_WAIT_CAP,
                jitter: Callable[[], float] = random.random) -> tuple[Any, int]:
    """Send one remote engine request, trying again while the answer says "try again": 429 always
    (the platform turned the request away unread), 502/503/504 only when ``repeatable`` (a read, or a
    cancel, which is harmless twice; a submit that got a 5xx may have started, so it is never resent).
    Each wait is the server's ``Retry-After`` (capped) or exponential backoff with jitter, and all waits
    together stay under ``total_cap``. When ``stopped()`` turns true (the person pressed Cancel), the
    last answer is returned at once. A dropped connection or timeout is tried again the same way when
    ``repeatable``, and raised once the tries run out. Returns that answer and how many times it was sent."""
    import requests

    waited = 0.0
    for attempt in range(1, attempts + 1):
        backoff = base_wait * (2 ** (attempt - 1)) * (0.5 + jitter() / 2)
        try:
            resp = send()
        except (requests.ConnectionError, requests.Timeout, ConnectionError, TimeoutError):
            if not repeatable or attempt == attempts or total_cap - waited < max(backoff, RETRY_AFTER_FLOOR) \
                    or stopped():
                raise
            resp, wait = None, max(backoff, RETRY_AFTER_FLOOR)
        else:
            status = resp.status_code
            if attempt == attempts or not (status == 429 or (repeatable and status in REMOTE_RETRY_STATUS)):
                return resp, attempt
            wait = min(retry_after(getattr(resp, "headers", None), backoff), total_cap - waited)
            if wait < RETRY_AFTER_FLOOR:
                return resp, attempt
        waited += wait
        while wait > 0 and not stopped():
            sleep(min(_NAP, wait))
            wait -= _NAP
        if stopped():
            if resp is None:
                raise ConnectionError("cancelled while the connection was down")
            return resp, attempt
    raise AssertionError("unreachable")


def status_of(exc: BaseException) -> int | None:
    """The HTTP status behind an error: FabricError keeps it in ``status``, requests in ``response``."""
    for status in (getattr(exc, "status", None), getattr(exc, "status_code", None),
                   getattr(getattr(exc, "response", None), "status_code", None)):
        if isinstance(status, int) and not isinstance(status, bool):
            return status
    return None


def windows_log_race(exc: BaseException) -> bool:
    """Windows refuses to open a Delta log file another process or thread is writing or renaming
    (os error 5 "Access is denied", os error 32 "being used by another process", os error 33 "another
    process has locked a portion of the file"). The file is complete a moment later, so the call is safe
    to repeat."""
    text = str(exc)
    return isinstance(exc, OSError) and "_delta_log" in text and (
        "os error 5)" in text or "os error 32)" in text or "os error 33)" in text)


def windows_file_held(exc: BaseException) -> bool:
    """delta-rs stopped because Windows says another program has one of the table's files open: a
    virus scanner, the search indexer or OneDrive reading a data file just written, or one VACUUM is
    deleting (os error 32, a sharing violation, or 33, a lock violation). Any file of the table, not only
    its log. Only a call that is safe to repeat (VACUUM, compaction) waits it out this way."""
    text = str(exc)
    return isinstance(exc, OSError) and ("os error 32)" in text or "os error 33)" in text)


# delta-rs (object_store) names the file it couldn't open, create or delete: "Unable to open file <path>: The process ..."
_HELD_PATH = re.compile(r"Unable to \w+ file (.+?): The process cannot access the file")


def held_file_path(exc: BaseException) -> str | None:
    """The file a windows_file_held error names, as delta-rs wrote it; None when it names none."""
    m = _HELD_PATH.search(str(exc))
    return m.group(1) if m else None


def held_write_message(what: str, exc: BaseException) -> str | None:
    """What to say when a write to a Delta table on this PC stopped because a file of the table is held
    (windows_file_held) and nothing was committed: the file and, where Windows says (file_locks), the
    program holding it. None for any other failure. The write isn't repeated by itself: its rows came
    from a query's stream, read once."""
    if not windows_file_held(exc):
        return None
    from pathlib import PureWindowsPath

    from . import file_locks
    path = held_file_path(exc)
    found = file_locks.holders(path) if path else []
    file = PureWindowsPath(path).name if path else ""
    if found:
        return (f"{what} stopped because {file}, one of the table's files, is open in {', '.join(found)}. Nothing "
                "was committed. Close it there, or wait for it to finish, and run it again.")
    return (f"{what} stopped because another program, such as OneDrive, a virus scanner or the search indexer, "
            f"has one of the table's files open{f' ({file})' if file else ''}. Nothing was committed. Wait a moment "
            "and run it again. If the project is in a folder OneDrive syncs, pause syncing while you work.")


def held_file_message(what: str) -> str:
    """What to say when a table's file is still held after ``local_retry`` waited it out (windows_file_held)."""
    return (f"{what} stopped because another program has one of the table's files open, such as a virus scanner, "
            "the search indexer or OneDrive. The table's rows are unchanged. Try again in a moment.")


_STAGED_COMMIT = re.compile(r"\d{20}\.json#\d+")


def staged_commit_race(exc: BaseException) -> bool:
    """Windows: two writers committing the same next version both stage it under one temporary name,
    ``_delta_log/NNN.json#1``, and the one that loses can't open it (os error 5). Elsewhere that
    loser is told the version exists and delta-rs makes its commit on the next one. Nothing was
    committed, so an append is safe to send again."""
    text = str(exc)
    return windows_log_race(exc) and "Unable to open file" in text and bool(_STAGED_COMMIT.search(text))


_DROPPED = ("error sending request", "timed out", "connection reset", "connection closed", "broken pipe",
            "status code: 500", "status code: 502", "status code: 503", "status code: 504", "status code: 408",
            "status code: 429")


def data_upload_dropped(exc: BaseException) -> bool:
    """A table write that failed uploading one of its data files, after object_store's own retries,
    on a dropped connection, a timeout or a 5xx. Nothing was committed (the Delta log is written only
    after every data file is in), so writing the table again is safe; the files already sent are
    never in the table. A failure writing the log itself isn't this: the commit may have gone in."""
    text = str(exc)
    low = text.lower()
    return ("Error performing PUT" in text and ".parquet" in text and "_delta_log" not in text
            and any(d in low for d in _DROPPED))


def log_commit_dropped(exc: BaseException) -> bool:
    """A table write that failed writing its Delta log entry on a dropped connection, a timeout or a
    5xx: the commit may have gone in. It is never written again by itself (an append would be in the
    table twice); the error says to check the table's history first."""
    text = str(exc)
    return "Error performing PUT" in text and "_delta_log" in text and any(d in text.lower() for d in _DROPPED)


_TOKEN_REFUSED = ("status code: 401", "invalidauthenticationinfo", "token is expired", "lifetime validation failed")


def write_token_refused(exc: BaseException) -> bool:
    """A table write that OneLake stopped because its sign-in token ran out partway through (401, or
    Azure's expired-token answer). delta-rs is given one token for the whole write, and a long write
    can outlast it (HD-034). The refused request wrote nothing; the caller checks the table's version
    before writing again, since the error's wording can't say whether the commit went in."""
    low = str(exc).lower()
    return "error performing" in low and any(m in low for m in _TOKEN_REFUSED)


T = TypeVar("T")


def retry_call(fn: Callable[[], T], retry_on: Callable[[BaseException], bool], attempts: int,
               wait: Callable[[int], float], sleep: Callable[[float], None] = time.sleep) -> T:
    """Call ``fn`` at most ``attempts`` times. After an error ``retry_on`` accepts, sleep
    ``wait(n)`` seconds (n is 1 before the second try, 2 before the third, ...) and call it again.
    Any other error, or the last try's, is raised as it is. Callers keep their own policy (what to
    retry, how many times, how long to wait); this is the one loop they share (EA-028)."""
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:
            if attempt == attempts or not retry_on(exc):
                raise
            sleep(wait(attempt))
    raise ValueError("attempts must be at least 1")


def local_retry(fn: Callable[[], T], attempts: int = 6, backoff: float = 0.05,
                when: Callable[[BaseException], bool] = windows_log_race) -> T:
    """Repeat ``fn`` while it hits the Windows Delta log race (or what ``when`` accepts), a bounded
    number of times: about 1.5 s in all. Only calls that are safe to repeat go through here; any other
    error is raised at once."""
    for attempt in range(attempts):
        try:
            return fn()
        except OSError as exc:
            if attempt == attempts - 1 or not when(exc):
                raise
            time.sleep(backoff * (2 ** attempt))
    raise AssertionError("unreachable")


def lost_commit(exc: BaseException, what: str) -> Exception | None:
    """The commit conflict a staged-commit race on Windows stands for (staged_commit_race), or None for any
    other error. Elsewhere delta-rs reports a writer that lost the race for a version as CommitFailedError,
    or makes it on the next version; on Windows it can surface as os error 5 on ``NNN.json#1`` instead.
    Nothing was committed, so the caller's change didn't happen: the same answer, in the same type."""
    return commit_conflict(what) if staged_commit_race(exc) else None


def commit_conflict(what: str) -> Exception:
    """delta-rs's CommitFailedError for a commit that lost the staged-commit race (see lost_commit)."""
    from deltalake.exceptions import CommitFailedError
    return CommitFailedError(f"Another writer committed {what} at the same moment, so this change wasn't "
                             "committed (Windows refused its staged commit). Nothing was changed by it; run it again.")


def local_commit(fn: Callable[[], T], what: str, attempts: int = 6, backoff: float = 0.05,
                 when: Callable[[BaseException], bool] = windows_log_race) -> T:
    """local_retry for a call that commits to a Delta table on this PC and is safe to repeat (OPTIMIZE,
    VACUUM, a table property). One that still loses the staged-commit race after its tries fails as
    delta-rs's own CommitFailedError (lost_commit), not as a raw OSError."""
    try:
        return local_retry(fn, attempts, backoff, when)
    except OSError as exc:
        conflict = lost_commit(exc, what)
        if conflict is None:
            raise
        raise conflict from exc


def is_retryable(exc: BaseException) -> bool:
    import requests
    from deltalake.exceptions import CommitFailedError

    from .leases import LeaseBusy

    if isinstance(exc, (LeaseBusy, CommitFailedError, requests.ConnectionError, requests.Timeout,
                        ConnectionError, TimeoutError)) or windows_log_race(exc):
        return True
    code = status_of(exc)
    if code is None:
        code = getattr(exc, "code", None)  # urllib's HTTPError; FabricError's code is a string
    return isinstance(code, int) and code in TRANSIENT_STATUS
