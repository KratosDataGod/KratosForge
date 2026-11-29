"""The local HTTP API: REST with OpenAPI at /api/v1 and MCP over Streamable HTTP at /mcp.

For tools that can't start a process (so can't use ``fabric-desktop mcp``) or don't speak MCP.
It is off until the person switches it on in Settings > Integrations; the app's engine then runs

    fabric-desktop integrations serve --port 47615 --parent-pid <engine pid>

as a child process, which stops when the engine does.

Every request passes ``Guard`` before anything else:

- it must arrive on 127.0.0.1, with a ``Host`` naming a loopback address and this port, and with
  no browser ``Origin`` (DNS rebinding and web pages can't reach it);
- on Windows, it must come from a program running as the same Windows account (peer.py), so on a
  shared PC or Remote Desktop server another person's program can't use a token it got hold of;
- it must carry ``Authorization: Bearer <token>`` for a connected tool (only the OpenAPI document
  and the health check are open); tokens are stored hashed and stop working when revoked;
- bodies over 1 MiB, or whose whole body doesn't arrive within 10 seconds in total, are refused, each tool is rate limited, and only a few calls run at once.

Resources (``fabric-desktop://`` URIs) are readable at /api/v1/resources/read?uri=... too.

Behind the guard, REST and MCP both call ``Registry.invoke``: the same permissions, approvals and
results as MCP over stdio. No endpoint can change settings, permissions or approvals.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from typing import Any, Callable

import anyio
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .. import __version__, app_settings, jsonfile
from . import peer
from .core import CallContext, Caller, IntegrationError, error_from, redacted
from .registry import Registry
from .store import IntegrationStore

MAX_BODY_BYTES = 1024 * 1024
REFUSED_EVERY = 10.0  # seconds between audit lines for the same refused request
# MCP over HTTP (the 2025-11-25 protocol) keeps a session per tool, at most MCP_SESSIONS at once. One
# with no request in flight and no open GET stream for MCP_SESSION_IDLE_SECONDS is closed, and the tool
# starts a new one (its old id answers 404). A tool killed without a DELETE frees its place after that,
# not after the SDK's 30 minutes, so 20 such tools can't lock the others out for half an hour.
MCP_SESSIONS = 20
MCP_SESSION_IDLE_SECONDS = 300.0
PRUNE_AT = 256        # entries in a per-tool map before what it no longer needs is let go
MAX_RESULT_BYTES = 1_000_000
RATE_PER_SECOND = 5.0      # sustained requests per tool
RATE_BURST = 30
MAX_CONCURRENT = 4         # calls running at once in this server
QUEUE_WAIT_SECONDS = 10.0
MAX_CONNECTIONS = 32       # open connections; past this a request gets 503 (uvicorn's limit_concurrency)
HEADER_SECONDS = 10.0      # a connection's request line and headers must all arrive within this
BODY_SECONDS = 10.0        # and then its whole body, within this in total (not per chunk)
IDLE_SECONDS = 5           # between requests on a kept-alive connection
LINGER_SECONDS = 2.0       # after a 400 for a bad head, how long what the client still sends is read and dropped
OPEN_PATHS = {"/api/v1/health", "/api/v1/openapi.json"}

STATUS = {"invalid_input": 400, "not_found": 404, "permission_denied": 403, "approval_denied": 403,
          "approval_required": 428, "conflict": 409, "timeout": 504, "cancelled": 409, "unavailable": 503,
          "integrations_disabled": 503, "too_large": 413, "rate_limited": 429, "upstream": 502, "failed": 422,
          "internal": 500}


def error_response(err: IntegrationError, headers: dict[str, str] | None = None, status: int | None = None) -> JSONResponse:
    # Redacted here too: some refusals echo what the caller sent (an unknown resource's URI).
    return JSONResponse({"ok": False, "error": redacted(err).to_dict()}, status_code=status or STATUS.get(err.code, 500), headers=headers)


class RateLimiter:
    """A token bucket per tool."""

    def __init__(self, rate: float = RATE_PER_SECOND, burst: int = RATE_BURST, clock: Callable[[], float] = time.monotonic):
        self.rate, self.burst, self.clock = rate, burst, clock
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()
        self._kept = 0  # entries after the last prune

    def allow(self, key: str) -> bool:
        with self._lock:
            now = self.clock()
            tokens, last = self._buckets.get(key, (float(self.burst), now))
            tokens = min(float(self.burst), tokens + (now - last) * self.rate)
            if tokens < 1:
                self._buckets[key] = (tokens, now)
                return False
            self._buckets[key] = (tokens - 1, now)
            if len(self._buckets) > max(PRUNE_AT, 2 * self._kept):
                self._prune(now)
            return True

    def _prune(self, now: float) -> None:
        """Forget buckets that have filled up again: a full bucket is the same as none. Otherwise the
        map would keep one for every tool this server has ever heard from (revoked ones included)."""
        self._buckets = {k: (tokens, last) for k, (tokens, last) in self._buckets.items()
                         if tokens + (now - last) * self.rate < self.burst}
        self._kept = len(self._buckets)


class Guard:
    """Loopback, Host, Origin, size, token and rate checks for every request."""

    def __init__(self, app: ASGIApp, store: IntegrationStore, port: int, limiter: RateLimiter | None = None,
                 registry: Registry | None = None, same_user: Callable[[int, int], bool] | None = None):
        self.app, self.store, self.port = app, store, port
        # (caller's port, this port) -> whether that program runs as this account; None checks nobody.
        self.same_user = same_user if same_user is not None else (peer.same_user if peer.checked() else None)
        self.limiter = limiter or RateLimiter()
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        self.registry = registry
        self._refused: dict[tuple[str, str], tuple[float, int]] = {}  # (reason, client) -> (last line, not written since)
        self._kept = 0  # entries after the last prune

    async def _refuse(self, scope: Scope, receive: Receive, send: Send, err: IntegrationError,
                      headers: dict[str, str] | None = None, status: int | None = None,
                      client: dict[str, Any] | None = None) -> None:
        self._audit(scope, err, client)
        await error_response(err, headers, status)(scope, receive, send)

    def _audit(self, scope: Scope, err: IntegrationError, client: dict[str, Any] | None) -> None:
        """Refused requests are audited too, but at most one line per reason and caller every
        REFUSED_EVERY seconds, so a flood can't fill the disk; the next line counts the rest."""
        audit = self.registry.audit if self.registry else None
        if audit is None:
            return
        key, now = (err.message, (client or {}).get("id", "")), time.monotonic()
        if len(self._refused) > max(PRUNE_AT, 2 * self._kept):
            # Let go of refusals past their window with nothing left to count: the next one would be
            # written anyway. One that still counts skipped refusals stays until its line reports them.
            self._refused = {k: v for k, v in self._refused.items() if v[1] or now - v[0] < REFUSED_EVERY}
            self._kept = len(self._refused)
        last, skipped = self._refused.get(key, (0.0, 0))
        if last and now - last < REFUSED_EVERY:
            self._refused[key] = (last, skipped + 1)
            return
        self._refused[key] = (now, 0)
        channel = "mcp-http" if scope.get("path", "").startswith("/mcp") else "api"
        ctx = CallContext(Caller((client or {}).get("id", ""), channel, (client or {}).get("name", "")))
        request = {"method": scope.get("method", ""), "path": scope.get("path", "")[:200]}
        if skipped:
            request["refused_since_last_line"] = skipped
        try:
            audit(ctx, "http_request", "", request, time.time(), 0.0, err, "")
        except Exception as exc:  # noqa: BLE001 - the refusal stands either way
            print(f"audit: could not record a refused request: {type(exc).__name__}: {exc}", file=sys.stderr)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        client, client_port = (scope.get("client") or ("", 0))[:2]
        if client not in ("127.0.0.1", "::1", "localhost"):
            await self._refuse(scope, receive, send, IntegrationError("permission_denied", "Only this PC can use the local API."))
            return
        if self.same_user is not None and not await anyio.to_thread.run_sync(self.same_user, int(client_port or 0), self.port):
            await self._refuse(scope, receive, send, IntegrationError(
                "permission_denied", "Only programs running as the Windows account KratosForge runs as can use the local API.",
                hint="Start the tool signed in to Windows as the same person as KratosForge."))
            return
        if headers.get("host") not in self.hosts:
            await self._refuse(scope, receive, send, IntegrationError(
                "permission_denied", "The Host header must be this PC's loopback address and port.",
                hint=f"Use http://127.0.0.1:{self.port}."))
            return
        if "origin" in headers:
            await self._refuse(scope, receive, send, IntegrationError(
                "permission_denied", "Requests from web pages aren't accepted.",
                hint="Call the API from a program, not from a browser."))
            return
        length = headers.get("content-length")
        if length is not None and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
            await self._refuse(scope, receive, send, IntegrationError("too_large", f"Requests are limited to {MAX_BODY_BYTES // 1024} KB."))
            return
        if scope["path"] not in OPEN_PATHS:
            auth = headers.get("authorization", "")
            token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            found = self.store.client_by_token(token) if token else None
            if found is None:
                await self._refuse(scope, receive, send, IntegrationError(
                    "permission_denied", "A valid token is required." if token else "Send Authorization: Bearer <token>.",
                    hint="KratosForge > Settings > Integrations shows the token when you connect a tool."),
                    {"WWW-Authenticate": "Bearer"}, 401)
                return
            if not self.limiter.allow(found["id"]):
                await self._refuse(scope, receive, send, IntegrationError(
                    "rate_limited", "Too many requests.", retryable=True, hint="Wait a second and try again."),
                    {"Retry-After": "1"}, client=found)
                return
            scope.setdefault("state", {})["fd_client"] = found
        # The whole body is read here, within BODY_SECONDS: a client that promises more than it sends
        # (a Content-Length it never fills, a chunked body that stalls) would otherwise hold its
        # connection, and one of MAX_CONNECTIONS, for as long as it liked.
        messages: list[Message] = []
        limited = _limit_body(receive)
        try:
            with anyio.fail_after(BODY_SECONDS):
                while not messages or (messages[-1]["type"] == "http.request" and messages[-1].get("more_body")):
                    messages.append(await limited())
        except TimeoutError:
            await self._refuse(scope, receive, send, IntegrationError(
                "timeout", f"The request body didn't all arrive within {BODY_SECONDS:g} seconds.", retryable=True,
                hint="Send the whole body, with a Content-Length that matches it."), {"Connection": "close"}, 408,
                client=scope.get("state", {}).get("fd_client"))
            return
        except IntegrationError as err:
            # The rest of the body is never read, so the connection can't carry another request.
            await self._refuse(scope, receive, send, err, {"Connection": "close"},
                               client=scope.get("state", {}).get("fd_client"))
            return
        if messages[-1]["type"] == "http.disconnect":
            return  # the client went away mid-body: nobody to answer
        await self.app(scope, _replay(messages, receive), send)


def _replay(messages: list[Message], receive: Receive) -> Receive:
    """The body Guard read, then the connection's own messages (a disconnect, for a long response)."""
    async def replayed() -> Message:
        return messages.pop(0) if messages else await receive()
    return replayed


def _limit_body(receive: Receive) -> Receive:
    """Stop reading a body without Content-Length once it passes the limit."""
    seen = 0

    async def limited() -> Message:
        nonlocal seen
        message = await receive()
        if message["type"] == "http.request":
            seen += len(message.get("body", b""))
            if seen > MAX_BODY_BYTES:
                raise IntegrationError("too_large", f"Requests are limited to {MAX_BODY_BYTES // 1024} KB.")
        return message
    return limited


def _not_json(constant: str) -> Any:
    raise ValueError(f"{constant} isn't JSON")


def _strict_json(raw: bytes) -> Any:
    """A body as JSON, held to what JSON is: no NaN or Infinity (Python's parser takes them), and no
    lone surrogate (an escaped half of a UTF-16 pair), which can't be written back out as UTF-8.
    Raises ValueError (UnicodeEncodeError is one) or RecursionError."""
    body = json.loads(raw, parse_constant=_not_json)
    json.dumps(body, ensure_ascii=False).encode("utf-8")
    return body


async def _http_error(request: Request, exc: Exception) -> Response:
    """No such path, or the wrong method for it: the API's error shape, not Starlette's plain text."""
    status = getattr(exc, "status_code", 500)
    if status == 404:
        err = IntegrationError("not_found", "There is no such endpoint.", hint="See /api/v1/openapi.json.")
    elif status == 405:
        err = IntegrationError("invalid_input", f"{request.method} isn't allowed here.", hint="See /api/v1/openapi.json.")
    else:
        err = IntegrationError("internal", "KratosForge hit an unexpected problem.")
    return error_response(err, status=status if status in (404, 405) else 500)


def openapi(registry: Registry, port: int) -> dict[str, Any]:
    """The OpenAPI 3.1 document, generated from the registry: one path per capability."""
    error = {"type": "object", "properties": {"ok": {"const": False}, "error": {"$ref": "#/components/schemas/Error"}},
             "required": ["ok", "error"]}
    errors = {str(code): {"description": text, "content": {"application/json": {"schema": error}}}
              for code, text in [(400, "Invalid input"), (401, "No or bad token"), (403, "Not allowed"),
                                 (404, "Not found"), (428, "Waiting for the person's approval; call again later"),
                                 (429, "Rate limited"), (503, "Unavailable or turned off")]}
    paths: dict[str, Any] = {
        "/api/v1/health": {"get": {"summary": "Is the API up", "security": [], "operationId": "health",
                                   "responses": {"200": {"description": "Up"}}}},
        "/api/v1/capabilities": {"get": {"summary": "List capabilities with schemas, permissions and availability for this token",
                                         "operationId": "listCapabilities", "responses": {"200": {"description": "Capabilities"}, **errors}}},
        "/api/v1/resources": {"get": {"summary": "List fabric-desktop:// resources and resource templates this token can read",
                                      "operationId": "listResources", "responses": {"200": {"description": "Resources"}, **errors}}},
        "/api/v1/resources/read": {"get": {
            "summary": "Read a fabric-desktop:// resource; paging and options go in its query",
            "operationId": "readResource",
            "parameters": [{"name": "uri", "in": "query", "required": True, "schema": {"type": "string", "maxLength": 2000},
                            "example": "fabric-desktop://notebooks?limit=50"}],
            "responses": {"200": {"description": "The same result as the capability behind it"}, **errors}}},
    }
    for cap in registry.all():
        paths[f"/api/v1/capabilities/{cap.id}/invoke"] = {"post": {
            "operationId": cap.id, "summary": cap.title, "description": cap.description,
            "x-fabric-desktop": {"permission": cap.permission, "read_only": cap.read_only, "destructive": cap.destructive,
                                 "approval": cap.approval, "locations": list(cap.locations), "version": cap.version},
            "requestBody": {"required": False, "content": {"application/json": {"schema": {
                "type": "object", "properties": {"arguments": cap.input_schema}, "additionalProperties": False}}}},
            "responses": {"200": {"description": "Done", "content": {"application/json": {"schema": {
                "type": "object", "properties": {"ok": {"const": True}, "capability": {"type": "string"},
                                                 "seconds": {"type": "number"}, "result": cap.output_schema},
                "required": ["ok", "result"]}}}}, **errors}}}
    return {"openapi": "3.1.0",
            "info": {"title": "KratosForge local API", "version": __version__,
                     "description": "KratosForge's capabilities for external tools, on this PC only. "
                                    "The same capabilities as the MCP server, with the same permissions and approvals."},
            "servers": [{"url": f"http://127.0.0.1:{port}"}],
            "security": [{"bearer": []}],
            "components": {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}},
                           "schemas": {"Error": {"type": "object", "required": ["code", "message", "retryable"], "properties": {
                               "code": {"type": "string"}, "message": {"type": "string"}, "hint": {"type": "string"},
                               "retryable": {"type": "boolean"}, "details": {"type": "object"}}}}},
            "paths": paths}


def build_app(registry: Registry, store: IntegrationStore, port: int, service_factory: Callable[[], Any] | None = None,
              limiter: RateLimiter | None = None, refresh: Callable[[], Any] | None = None,
              same_user: Callable[[int, int], bool] | None = None) -> ASGIApp:
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
    from mcp.server.transport_security import TransportSecuritySettings

    from .mcp_server import ServiceHolder, build_server

    holder = ServiceHolder(service_factory)
    slots = anyio.Semaphore(MAX_CONCURRENT)

    def caller_of(request: Request) -> Caller:
        client = request.scope["state"]["fd_client"]
        return Caller(client["id"], "api", client["name"])

    async def health(request: Request) -> Response:
        return JSONResponse({"ok": True, "product": "KratosForge", "version": __version__})

    async def spec(request: Request) -> Response:
        return JSONResponse(openapi(registry, port))

    async def capabilities(request: Request) -> Response:
        ctx = CallContext(caller_of(request))
        return JSONResponse({"ok": True, "capabilities": registry.describe(ctx)})

    async def resources(request: Request) -> Response:
        ctx = CallContext(caller_of(request))
        rows = [{"uri": cap.resource, "template": bool(cap.resource_params), "capability": cap.id, "title": cap.title,
                 "description": cap.description}
                for cap in registry.resources() if registry.availability(cap, ctx)[0] != "unavailable"]
        return JSONResponse({"ok": True, "resources": rows})

    def refuse(request: Request, cap_id: str, arguments: Any, err: IntegrationError,
               headers: dict[str, str] | None = None) -> Response:
        """A call refused before Registry.invoke, recorded like one it refuses (PR-AI-010)."""
        registry.refused(CallContext(caller_of(request)), cap_id, arguments, err)
        return error_response(err, headers)

    async def read(request: Request) -> Response:
        uri = request.query_params.get("uri", "")
        try:
            cap, args = registry.resolve(uri)
        except IntegrationError as err:
            return refuse(request, "resources/read", {"uri": uri}, err)
        return await _run(request, cap.id, args)

    async def invoke(request: Request) -> Response:
        cap_id = request.path_params["cap_id"]
        try:
            raw = await request.body()
            body = _strict_json(raw) if raw.strip() else {}
        except IntegrationError as err:
            return refuse(request, cap_id, None, err)
        except RecursionError:  # json.loads gives up on JSON nested past Python's recursion limit
            return refuse(request, cap_id, None, IntegrationError("invalid_input", "The body is nested too deeply.",
                                                                  hint="Send flatter arguments."))
        except ValueError:
            return refuse(request, cap_id, None, IntegrationError("invalid_input", "The body must be JSON: {\"arguments\": {...}}."))
        if not isinstance(body, dict) or not isinstance(body.get("arguments", {}), dict) or set(body) - {"arguments"}:
            return refuse(request, cap_id, None, IntegrationError("invalid_input", "The body must be {\"arguments\": {...}}."))
        return await _run(request, cap_id, body.get("arguments") or {})

    async def _run(request: Request, cap_id: str, arguments: dict[str, Any]) -> Response:
        cap = registry.get(cap_id)
        ctx = CallContext(caller_of(request), timeout=cap.timeout if cap else 60.0)

        def sized(value: Any) -> str:
            text = json.dumps({"ok": True, "capability": cap_id, "seconds": ctx.seconds, "result": value}, default=str)
            if len(text.encode()) > MAX_RESULT_BYTES:  # refused before the line is written, so it says so
                raise IntegrationError("too_large", "The result is bigger than the API returns.",
                                       hint="Ask for a smaller page (limit).")
            return text

        def run() -> Any:
            service = holder.get() if cap is not None and cap.needs_service else None
            return registry.invoke(service, cap_id, arguments, ctx, finish=sized)

        with anyio.move_on_after(QUEUE_WAIT_SECONDS) as waiting:
            await slots.acquire()
        if waiting.cancelled_caught:
            return refuse(request, cap_id, arguments, IntegrationError(
                "rate_limited", "KratosForge is busy with other calls.", retryable=True, hint="Try again shortly."),
                {"Retry-After": "5"})
        result: dict[str, Any] = {}
        try:
            async with anyio.create_task_group() as tg:
                async def call() -> None:
                    try:
                        result["value"] = await anyio.to_thread.run_sync(run, abandon_on_cancel=True)
                    except Exception as exc:  # noqa: BLE001 - shaped below
                        result.setdefault("error", exc)
                    tg.cancel_scope.cancel()

                async def watch() -> None:
                    while True:  # a client that hangs up cancels its call
                        await anyio.sleep(0.25)
                        if await request.is_disconnected():
                            ctx.cancel()
                            result["error"] = IntegrationError("cancelled", "The client disconnected.")
                            tg.cancel_scope.cancel()
                            return
                tg.start_soon(call)
                tg.start_soon(watch)
        finally:
            slots.release()
        if "error" in result:
            return error_response(error_from(result["error"]))
        return Response(result["value"], media_type="application/json")

    def mcp_caller(ctx: Any) -> Caller:
        client = ctx.request.scope["state"]["fd_client"]
        return Caller(client["id"], "mcp-http", client["name"])

    mcp = build_server(registry, service_factory, caller_for=mcp_caller, refresh=refresh)
    manager = StreamableHTTPSessionManager(
        app=mcp, max_request_body_size=MAX_BODY_BYTES, max_sessions=MCP_SESSIONS,
        session_idle_timeout=MCP_SESSION_IDLE_SECONDS,
        security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=sorted(Guard(None, store, port).hosts),  # type: ignore[arg-type]
                                                    allowed_origins=[]))

    class MCPEndpoint:  # a plain ASGI app, so /mcp is served without a redirect to /mcp/
        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
            await manager.handle_request(scope, receive, send)

    app = Starlette(routes=[Route("/api/v1/health", health), Route("/api/v1/openapi.json", spec),
                            Route("/api/v1/capabilities", capabilities),
                            Route("/api/v1/capabilities/{cap_id}/invoke", invoke, methods=["POST"]),
                            Route("/api/v1/resources", resources), Route("/api/v1/resources/read", read),
                            Route("/mcp", MCPEndpoint(), methods=["GET", "POST", "DELETE"])],
                    exception_handlers={404: _http_error, 405: _http_error, 500: _http_error},
                    lifespan=lambda _app: manager.run())
    return Guard(app, store, port, limiter, registry, same_user)


# ---- running it

def _protocol() -> type:
    """uvicorn's h11 protocol, plus a deadline for each request's headers.

    uvicorn times a connection out only between requests, so a program that connects and sends
    nothing, or a byte at a time, would hold its connection (and, with MAX_CONNECTIONS, a slot) for
    as long as it liked. Here the request line and headers must all arrive within HEADER_SECONDS of
    the connection opening, or of the last response. A request that is running is never cut off.
    """
    import h11
    from uvicorn.protocols.http.h11_impl import H11Protocol

    class Protocol(H11Protocol):
        _deadline: asyncio.TimerHandle | None = None
        _lingering = False

        def connection_made(self, transport: asyncio.Transport) -> None:  # type: ignore[override]
            super().connection_made(transport)
            self._arm()

        def on_response_complete(self) -> None:
            super().on_response_complete()
            self._arm()

        def connection_lost(self, exc: Exception | None) -> None:
            if self._deadline is not None:
                self._deadline.cancel()
            super().connection_lost(exc)

        def data_received(self, data: bytes) -> None:
            if self._lingering:
                return  # the rest of a head already answered with a 400: read and dropped
            super().data_received(data)

        def eof_received(self) -> None:
            if self._lingering:
                self.transport.close()
                return
            super().eof_received()

        def _arm(self) -> None:
            if self._lingering:
                return  # closing after a 400: only the LINGER_SECONDS timer may end it
            if self._deadline is not None:
                self._deadline.cancel()
            self._deadline = self.loop.call_later(HEADER_SECONDS, self._headers_late)

        def send_400_response(self, msg: str) -> None:
            # A request line or headers h11 can't take (too big, malformed): answered in the API's
            # error shape, like every other refusal, rather than uvicorn's plain text.
            body = json.dumps({"ok": False, "error": IntegrationError(
                "invalid_input", "The request line or headers are malformed or too big.").to_dict()}).encode()
            headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                       (b"connection", b"close")]
            self.transport.write(self.conn.send(h11.Response(status_code=400, headers=headers, reason=b"Bad Request")))
            self.transport.write(self.conn.send(h11.Data(data=body)))
            self.transport.write(self.conn.send(h11.EndOfMessage()))
            # Not close() at once: closing with the rest of the head still unread resets the connection, and
            # on Windows a reset throws the 400 away before the client reads it. Half-close instead, so the
            # client reads the answer and then the end, drop what it still sends, and close when it does,
            # or after LINGER_SECONDS at most.
            self._lingering = True
            if self._deadline is not None:
                self._deadline.cancel()
            if self.transport.can_write_eof():
                self.transport.write_eof()
            self._deadline = self.loop.call_later(LINGER_SECONDS, self.transport.close)

        def _headers_late(self) -> None:
            if (self.cycle is None or self.cycle.response_complete) and not self.transport.is_closing():
                self.transport.close()

    return Protocol


def server_config(app: ASGIApp, port: int) -> Any:
    """The local API's uvicorn settings: loopback only, a cap on open connections, and deadlines.

    No proxy headers: the caller's address and port come from the socket, and request headers
    never decide who is calling.
    """
    import uvicorn

    return uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False,
                          timeout_graceful_shutdown=10, server_header=False, http=_protocol(), proxy_headers=False,
                          # uvicorn counts the new connection too, and refuses at the limit
                          limit_concurrency=MAX_CONNECTIONS + 1, timeout_keep_alive=IDLE_SECONDS)


def _parent_alive(pid: int) -> bool:
    if pid <= 0:
        return True
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # type: ignore[attr-defined]  # Windows-only; PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))  # type: ignore[attr-defined]  # Windows-only
        ctypes.windll.kernel32.CloseHandle(handle)  # type: ignore[attr-defined]  # Windows-only
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def serve(port: int, parent_pid: int = 0) -> int:
    """``fabric-desktop integrations serve``: run until stopped, or until the app's engine ends."""
    import uvicorn

    from . import policy
    from ..service import data_dir
    from .mcp_server import _engine_service
    from .audit import IntegrationAudit
    from .extensions import ExtensionHost
    from .permissions import PermissionAuthorizer
    from .registry import default_registry

    root = data_dir()
    store = IntegrationStore.at(root)
    rules, settings = policy.current(), store.settings()
    if rules["enabled"] is False or not rules["http"]:
        key = "integrations" if rules["enabled"] is False else "integrations_http"
        print("Your organization doesn't allow the local API on this PC. " + app_settings.ask_it(key), file=sys.stderr)
        return 2
    if not settings["enabled"] or not settings["http_enabled"]:
        print("The local API is turned off in Settings > Integrations.", file=sys.stderr)
        return 2
    if peer.checked() and peer.listener_is_other_user(port):
        print(f"Another Windows account's program is listening on port {port} on this PC (or Windows wouldn't say "
              "who is), so the local API didn't start: your tools would be sending their requests, and their tokens, "
              "to that program. On a shared PC or a multi-session host (Azure Virtual Desktop, Citrix) that is usually "
              "another person's KratosForge, which got the port first: add your tools as MCP tools instead, which "
              "need no port. Otherwise ask your IT team to check this PC.", file=sys.stderr)
        return 2
    registry = default_registry()
    registry.authorizer = PermissionAuthorizer(store)
    registry.audit = IntegrationAudit(store).record
    extensions = ExtensionHost(registry, store)
    extensions.sync()
    app = build_app(registry, store, port, _engine_service, refresh=extensions.sync)
    server = uvicorn.Server(server_config(app, port))
    state = root / "integrations" / "http.json"

    def watch() -> None:
        # http.json tells the app the API is up, so it is written only once uvicorn is listening.
        while not server.started and not server.should_exit:
            time.sleep(0.05)
        if server.started:
            jsonfile.write_text(state, json.dumps({"pid": os.getpid(), "port": port, "started_at": time.time()}))
        while not server.should_exit:
            if not _parent_alive(parent_pid):
                server.should_exit = True
                return
            time.sleep(1)

    threading.Thread(target=watch, daemon=True, name="parent-watch").start()
    try:
        server.run()
    finally:
        state.unlink(missing_ok=True)
    return 0
