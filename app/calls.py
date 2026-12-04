"""One structured log line per tool call, so problems seen on the device can be traced.

Each line has the tool's name, its status, how long it took and how long the spoken
reply is, for example:

    tool=get_weather status=ok duration_ms=412 reply_chars=118

It never holds the question, the reply's text, a place name or any token. A tool reports
a status other than "ok" with `set_status`; it's kept in a context variable, so it
follows the call through every coroutine it awaits.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable
from contextvars import ContextVar

from speech import speakable

log = logging.getLogger("aipi-claude-mcp.calls")

_status: ContextVar[str] = ContextVar("tool_status", default="ok")


def set_status(status: str) -> None:
    """Record why this call's reply is not a normal answer: 'timeout', 'not_found', ..."""
    _status.set(status)


async def run_tool(tool: str, reply: Awaitable[str]) -> str:
    """Await a tool's reply, make it speakable, and log one line about the call."""
    started = time.monotonic()
    token = _status.set("ok")
    status, text = "exception", ""
    try:
        raw = await reply
        text = speakable(raw)
        status = _status.get()
        if not text and raw.strip():
            # Never let the clean-up silence a real reply.
            text = raw.strip()
            status = f"{status}:unspeakable" if status != "ok" else "unspeakable"
        return text
    except Exception as e:
        status = f"exception:{type(e).__name__}"
        raise
    finally:
        _status.reset(token)
        log.info(
            "tool=%s status=%s duration_ms=%d reply_chars=%d",
            tool,
            status,
            round((time.monotonic() - started) * 1000),
            len(text),
        )
