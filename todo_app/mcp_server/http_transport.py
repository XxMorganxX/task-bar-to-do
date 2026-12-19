"""
Streamable-HTTP transport for the todo MCP server.

One long-lived endpoint that every MCP client connects to, instead of each client spawning
its own stdio server process. The menu bar app hosts it in a background thread;
`python -m todo_app.mcp_server --http` runs it on its own.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Optional

from todo_app import settings
from todo_app.mcp_server import config

logger = logging.getLogger(__name__)


class LoopbackOnly:
    """ASGI middleware that turns away requests a web page could make.

    The endpoint has no auth. Binding to loopback keeps other machines out, but not the
    user's own browser. A page can reach a loopback port two ways: by pointing its own
    hostname at 127.0.0.1 (DNS rebinding), which still sends that hostname as `Host`, or
    with a cross-site request, which carries the page's `Origin`. MCP clients address the
    server by its loopback name and send no foreign `Origin`.
    """

    def __init__(self, app, *, host: str, port: int):
        self._app = app
        self._hosts = {f"{name}:{port}" for name in (host, "localhost")}
        self._origins = {f"http://{name}" for name in self._hosts}

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not self._is_local(scope):
            await send(
                {
                    "type": "http.response.start",
                    "status": 403,
                    "headers": [(b"content-type", b"text/plain; charset=utf-8")],
                }
            )
            await send({"type": "http.response.body", "body": config.ERROR_HTTP_NOT_LOCAL.encode()})
            return
        await self._app(scope, receive, send)

    def _is_local(self, scope) -> bool:
        headers = {name: value.decode("latin-1") for name, value in scope["headers"]}
        origin = headers.get(b"origin")
        addressed_to_us = headers.get(b"host", "").lower() in self._hosts
        return addressed_to_us and (origin is None or origin in self._origins)


class McpHttpServer:
    """Serves the todo tools over HTTP, normally from a background thread of a host process.

    `start()` is best-effort: a busy port or a failed import is logged and leaves the
    endpoint off. It never raises into the host, because the host is the menu bar app and
    must keep running without it.
    """

    def __init__(
        self,
        *,
        host: str = settings.MCP_HTTP_HOST,
        port: int = settings.MCP_HTTP_PORT,
        service=None,
    ):
        self.host = host
        self.port = port
        self.url = f"http://{host}:{port}{config.HTTP_PATH}"
        self._service = service
        self._uvicorn = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        """Begin serving in the background and return at once. Port 0 means off."""
        if not self.port:
            logger.info("Todo MCP HTTP endpoint is off (port 0)")
            return
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._serve_or_log, name="todo-mcp-http", daemon=True)
        self._thread.start()

    def serve_forever(self) -> None:
        """Serve on the calling thread until `stop()`.

        Raises if the server cannot be built, and exits with SystemExit if the port cannot
        be bound (that is how uvicorn reports it, after logging the reason).
        """
        # Imported here rather than at module top: FastMCP and its dependencies take a
        # noticeable moment to load, and start() must not spend it on the host's main thread.
        import uvicorn
        from starlette.middleware import Middleware

        from todo_app.mcp_server.server import create_server

        app = create_server(self._service).http_app(
            path=config.HTTP_PATH,
            # No per-client session lives on the server, so restarting it strands nobody.
            stateless_http=True,
            json_response=True,
            middleware=[Middleware(LoopbackOnly, host=self.host, port=self.port)],
        )
        self._uvicorn = uvicorn.Server(
            uvicorn.Config(
                app,
                host=self.host,
                port=self.port,
                # Leave the host's logging setup alone; uvicorn's startup lines go through it.
                log_config=None,
                log_level="info",
                access_log=False,
            )
        )
        self._uvicorn.run()

    def wait_until_ready(self, timeout: float) -> bool:
        """True once the endpoint accepts connections; False if it is off or failed to start."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._uvicorn is not None and self._uvicorn.started:
                return True
            if self._thread is None or not self._thread.is_alive():
                return False
            time.sleep(config.HTTP_READY_POLL_SECONDS)
        return False

    def stop(self) -> None:
        if self._uvicorn is not None:
            self._uvicorn.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=config.HTTP_STOP_TIMEOUT_SECONDS)
        self._uvicorn = None
        self._thread = None

    def _serve_or_log(self) -> None:
        try:
            self.serve_forever()
        except SystemExit:
            logger.warning("Todo MCP HTTP endpoint is off: could not listen on %s:%s", self.host, self.port)
        except Exception:
            logger.exception("Todo MCP HTTP endpoint is off: it failed to start")
