"""MCP server that lets an AiPi voice assistant hand questions to Claude.

Claude runs through headless Claude Code on the user's own Claude subscription. The server speaks the
MCP Streamable HTTP transport at /mcp and the legacy SSE transport at /sse, serves plan
usage at /usage.json, and requires a bearer token everywhere except /healthz.
"""

from __future__ import annotations

import hmac
import logging
import os
from pathlib import Path
from typing import Any

import uvicorn
from mcp.server.mcpserver import MCPServer
from starlette.responses import JSONResponse, PlainTextResponse

import places
from calls import run_tool, set_status
from claude_cli import Claude
from usage import UsageCache

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("aipi-claude-mcp")

TOKEN = os.environ.get("AIPI_MCP_TOKEN", "")
PORT = int(os.environ.get("PORT", "8000"))
USAGE_FILE = os.environ.get("USAGE_FILE") or str(
    Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser() / "aipi-usage.json"
)

usage = UsageCache(Path(USAGE_FILE))
claude = Claude(usage, places.spoken_time)

mcp = MCPServer(
    name="claude",
    instructions=(
        "Use ask_claude for questions that need careful reasoning, up-to-date information "
        "from the web, or more knowledge than you have. Pass the user's request in full. "
        "Use get_weather and get_time for weather and clock questions, and claude_usage "
        "when the user asks how much of their Claude plan is left."
    ),
)


@mcp.tool()
async def ask_claude(question: str, new_conversation: bool = False) -> str:
    """Ask Claude a question and get a short spoken answer.

    Use it for hard questions, current events, calculations, advice, explanations or
    anything you are unsure about. Claude can search the web.

    Args:
        question: The user's request, in full, in their own words.
        new_conversation: True when the user starts a new topic, so earlier questions
            are forgotten. Follow-up questions should leave this false.
    """
    return await run_tool("ask_claude", claude.ask(question, new_conversation))


def _window_sentences(label: str, window: dict[str, Any]) -> str | None:
    pct = window.get("used_pct")
    if pct is None:
        return None
    text = f"You've used {round(pct)} percent of your {label} limit."
    when = places.spoken_time(window.get("resets_at"))
    return f"{text} It resets {when}." if when else text


@mcp.tool()
async def claude_usage() -> str:
    """Say how much of the Claude plan's usage limits and the conversation's context is used.

    Use it when the user asks how much Claude they have left, or when limits reset. The
    numbers come from the last real question, so they can be a little out of date.
    """
    return await run_tool("claude_usage", _usage_reply())


async def _usage_reply() -> str:
    parts = [
        s
        for s in (
            _window_sentences("five-hour", usage.window("session")),
            _window_sentences("weekly", usage.window("weekly")),
        )
        if s
    ]
    if parts:
        text = " ".join(parts)
    else:
        set_status("no_data")
        text = "I don't know the plan's usage yet. It's reported after the next question to Claude."
    ctx = usage.context.get("used_pct")
    if ctx is not None and claude.session_id:
        text += f" This conversation is using {round(ctx)} percent of Claude's memory."
    return text


@mcp.tool()
async def get_weather(location: str = "") -> str:
    """Current weather and today's forecast for a place, as a short spoken answer.

    Args:
        location: A city, optionally with state or country, such as "Chicago, IL" or
            "Paris, France". Leave empty for the default location.
    """
    return await run_tool("get_weather", places.get_weather(location))


@mcp.tool()
async def get_time(timezone: str = "") -> str:
    """The current local time and date, or the time somewhere else.

    Args:
        timezone: An IANA time zone such as "Europe/London", or a city name such as
            "Tokyo". Leave empty for the local time.
    """
    return await run_tool("get_time", places.get_time(timezone))


class BearerAuth:
    """ASGI middleware: every path except /healthz needs Authorization: Bearer <token>."""

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] in ("http", "websocket") and scope["path"] != "/healthz":
            got = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(got, self.expected):
                await JSONResponse({"error": "unauthorized"}, status_code=401)(scope, receive, send)
                return
        await self.app(scope, receive, send)


@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(_request: Any) -> PlainTextResponse:
    return PlainTextResponse("ok")


@mcp.custom_route("/usage.json", methods=["GET"])
async def usage_json(_request: Any) -> JSONResponse:
    return JSONResponse(usage.snapshot(), headers={"Cache-Control": "no-store"})


def main() -> None:
    if len(TOKEN) < 24:
        raise SystemExit("Set AIPI_MCP_TOKEN to a random string of at least 24 characters.")
    if any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")):
        raise SystemExit("This server never uses an API key. Remove ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN.")
    if not os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        raise SystemExit("Set CLAUDE_CODE_OAUTH_TOKEN (create one with `claude setup-token`).")
    uvicorn.run(BearerAuth(build_app(), TOKEN), host="0.0.0.0", port=PORT, proxy_headers=True)


def build_app() -> Any:
    """Streamable HTTP at /mcp, plus the legacy SSE transport at /sse and /messages/.

    host="0.0.0.0" turns off the SDK's localhost-only Host check: requests arrive
    through Tailscale Funnel with the node's public name, and the bearer token
    guards them.
    """
    app = mcp.streamable_http_app(host="0.0.0.0", stateless_http=True, json_response=True)
    # The SSE transport needs no lifespan, so its two routes join the streamable
    # app, which keeps its own session-manager lifespan.
    sse = mcp.sse_app(host="0.0.0.0")
    app.router.routes.extend(r for r in sse.routes if getattr(r, "path", None) in ("/sse", "/messages"))
    return app


if __name__ == "__main__":
    main()
