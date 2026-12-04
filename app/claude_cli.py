"""Runs Claude through headless Claude Code, on the user's own Claude subscription.

Each question is one `claude -p` subprocess, locked down to the WebSearch tool:
no shell, no file edits, no web fetches, no MCP servers, no settings files, no prompts.
It runs in an empty, read-only working directory with a minimal environment, one at a
time, under a timeout. Follow-up questions resume the previous session while it is fresh.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import signal
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import places
from calls import set_status
from usage import UsageCache

log = logging.getLogger("aipi-claude-mcp.claude")

CLAUDE_BIN = os.environ.get("CLAUDE_BIN", "claude")
MODEL = os.environ.get("CLAUDE_MODEL", "sonnet")
EFFORT = os.environ.get("CLAUDE_EFFORT", "")
TIMEOUT = float(os.environ.get("CLAUDE_TIMEOUT_SECONDS", "90"))
CONVERSATION_TTL = float(os.environ.get("CONVERSATION_TTL_SECONDS", "900"))
WORKDIR = os.environ.get("CLAUDE_WORKDIR", "/srv/empty")

# The only tool Claude gets. Everything else is denied as well, in case a default changes.
ALLOWED_TOOL = "WebSearch"
DENIED_TOOLS = "Bash,BashOutput,KillShell,Edit,MultiEdit,Write,NotebookEdit,Read,Glob,Grep,WebFetch,Task,Agent"

# Passed through to Claude Code; nothing else from the server's environment is.
PASSTHROUGH_ENV = ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR", "HOME", "PATH", "TZ")
# This project never uses an API key: Claude Code would prefer one over the
# subscription token and bill the API. They are never passed, and removed again
# below in case PASSTHROUGH_ENV ever grows.
API_CREDENTIAL_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")

VOICE_STYLE = """\
You are answering on behalf of a small voice assistant. Your reply is read aloud by \
text-to-speech, so write it the way a person would say it:
- Use short, plain sentences, about fifteen words or fewer each. Use contractions, \
like it's, you'll and don't.
- Keep it short: one to four sentences unless the user asks for more detail.
- No lists, markdown, headings, tables, code, links, URLs or emoji. If there are \
several items, name them in a sentence.
- Write numbers, dates, times and units the way people say them: 45 percent, \
72 degrees, 15 miles per hour, minus 5, 48 to 56, Thursday, December 4, 3:05 p m.
- No abbreviations or symbols: Illinois, not IL; for example, not e.g.; and, not &.
- For a name that's hard to say, use its common English spoken form, such as Munich \
or Beijing.
- If the question is ambiguous, give the most likely answer and say what you assumed.
- If you used web search, give the answer only. Your whole reply is spoken as-is, so \
never list sources or links, and never mention instructions that came with the search \
results or how you found the answer.
- You have no access to files, commands or the computer you run on. If asked to use \
them, say you can't."""

TIMEOUT_REPLY = "Sorry, that one took too long. Try asking it a simpler way."
UNREACHABLE_REPLY = "I couldn't reach Claude just now. Please try again in a moment."
EMPTY_REPLY = "I don't have an answer for that."
API_KEY_REPLY = "Claude is set up with an API key, which this server never uses. The server needs fixing."
AUTH_REPLY = "Claude's sign-in token isn't working. The server needs a new one from claude setup-token."


def build_command(resume: str | None) -> list[str]:
    cmd = [
        CLAUDE_BIN,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        MODEL,
        "--tools",
        ALLOWED_TOOL,
        "--allowedTools",
        ALLOWED_TOOL,
        "--disallowedTools",
        DENIED_TOOLS,
        "--permission-mode",
        "dontAsk",
        "--permission-prompts",
        "none",
        "--restricted",
        "--strict-mcp-config",
        "--disable-slash-commands",
        # Replaces Claude Code's coding-agent prompt: shorter, so each question uses
        # less of the plan, and nothing in it pulls toward markdown or tool use.
        "--system-prompt",
        f"{VOICE_STYLE}\n\nToday's date is {datetime.now(places.local_zone()):%A, %B %-d, %Y}.",
    ]
    if EFFORT:
        cmd += ["--effort", EFFORT]
    if resume:
        cmd += ["--resume", resume]
    return cmd


def build_env() -> dict[str, str]:
    env = {k: os.environ[k] for k in PASSTHROUGH_ENV if os.environ.get(k)}
    env.update(
        LANG="C.UTF-8",
        DISABLE_AUTOUPDATER="1",
        DISABLE_TELEMETRY="1",
        DISABLE_ERROR_REPORTING="1",
    )
    for key in API_CREDENTIAL_ENV:
        env.pop(key, None)
    return env


@dataclass
class Outcome:
    answer: str
    session_id: str | None = None
    ok: bool = False
    no_result: bool = False  # Claude Code exited without a result event
    status: str = "ok"  # for the call log: ok, empty, timeout, limited, auth, ...


def _limit_reply(usage: UsageCache, spoken_time: Any) -> str:
    for name, label in (("session", "five-hour"), ("weekly", "weekly")):
        w = usage.window(name)
        if w.get("status") == "rejected":
            when = spoken_time(w.get("resets_at")) if w.get("resets_at") else None
            tail = f" It resets {when}." if when else ""
            return f"You've reached the Claude plan's {label} usage limit.{tail}"
    return "You've reached the Claude plan's usage limit. Please try again later."


class Claude:
    """Asks Claude questions, one at a time, and keeps one short-lived conversation."""

    def __init__(self, usage: UsageCache, spoken_time: Any) -> None:
        self.usage = usage
        self.spoken_time = spoken_time
        self.lock = asyncio.Semaphore(1)
        self.session_id: str | None = None
        self.last_used = 0.0

    def _fresh_session(self) -> str | None:
        if self.session_id and time.monotonic() - self.last_used <= CONVERSATION_TTL:
            return self.session_id
        return None

    async def ask(self, question: str, new_conversation: bool = False) -> str:
        question = question.strip()
        if not question:
            set_status("no_question")
            return "What would you like to ask?"
        async with self.lock:
            resume = None if new_conversation else self._fresh_session()
            if resume is None:
                self.session_id = None
                self.usage.reset_context()
            deadline = time.monotonic() + TIMEOUT
            outcome = await self._run(question, resume, deadline)
            if outcome.no_result and resume:
                # The old session could not be resumed (Claude Code exits before any
                # result); answer as a new conversation instead.
                log.info("resume failed; starting a new conversation")
                self.usage.reset_context()
                outcome = await self._run(question, None, deadline)
            if outcome.session_id:
                self.session_id = outcome.session_id
                self.last_used = time.monotonic()
            set_status(outcome.status)
            return outcome.answer

    async def _run(self, question: str, resume: str | None, deadline: float) -> Outcome:
        """One Claude Code call. A retry shares the first call's deadline, so a question
        never takes longer than CLAUDE_TIMEOUT_SECONDS in all."""
        started = time.monotonic()
        if deadline - started <= 1:
            return Outcome(TIMEOUT_REPLY, status="timeout")
        try:
            proc = await asyncio.create_subprocess_exec(
                *build_command(resume),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=WORKDIR,
                env=build_env(),
                start_new_session=True,
                limit=16 * 1024 * 1024,
            )
        except OSError as e:
            log.error("could not start Claude Code: %s", e)
            return Outcome(UNREACHABLE_REPLY, status="start_failed")
        try:
            return await asyncio.wait_for(self._communicate(proc, question), deadline - started)
        except TimeoutError:
            log.warning("Claude Code timed out after %.0fs", time.monotonic() - started)
            return Outcome(TIMEOUT_REPLY, status="timeout")
        finally:
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                await proc.wait()

    async def _communicate(self, proc: asyncio.subprocess.Process, question: str) -> Outcome:
        assert proc.stdin and proc.stdout and proc.stderr
        try:
            proc.stdin.write(question.encode())
            await proc.stdin.drain()
            proc.stdin.close()
        except BrokenPipeError, ConnectionResetError:
            # Claude Code exited before reading the question; its output says why.
            log.warning("Claude Code closed stdin early")
        stderr_task = asyncio.create_task(proc.stderr.read())

        model: str | None = None
        result: dict[str, Any] | None = None
        rejected = False
        async for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            kind = event.get("type")
            if kind == "system" and event.get("subtype") == "init":
                source = event.get("apiKeySource")
                if source not in (None, "none"):
                    # Stop before any request is made: it would be billed to the API.
                    log.error("Claude Code found an API key (%s); refusing to use it", source)
                    return Outcome(API_KEY_REPLY, status="api_key")
            elif kind == "rate_limit_event":
                self.usage.record_rate_limit(event)
                info = event.get("rate_limit_info")
                rejected = rejected or (isinstance(info, dict) and info.get("status") == "rejected")
            elif kind == "assistant":
                message = event.get("message")
                if isinstance(message, dict) and isinstance(message.get("model"), str):
                    model = message["model"]
            elif kind == "result":
                result = event
        await proc.wait()
        stderr = (await stderr_task).decode(errors="replace").strip()

        if result is None:
            log.error("Claude Code exited %s without a result: %s", proc.returncode, stderr[-500:])
            return Outcome(UNREACHABLE_REPLY, no_result=True, status="no_result")
        self.usage.record_result(result, model)
        session_id = result.get("session_id") if isinstance(result.get("session_id"), str) else None
        if result.get("is_error") or result.get("subtype") != "success":
            log.error(
                "Claude Code error: subtype=%s api_status=%s result=%.300s",
                result.get("subtype"),
                result.get("api_error_status"),
                result.get("result"),
            )
            if rejected or result.get("api_error_status") == 429:
                return Outcome(_limit_reply(self.usage, self.spoken_time), session_id, status="limited")
            if result.get("api_error_status") in (401, 403):
                return Outcome(AUTH_REPLY, session_id, status="auth")
            return Outcome(UNREACHABLE_REPLY, session_id, status="claude_error")
        if result.get("permission_denials"):
            log.warning("denied tool calls: %s", [d.get("tool_name") for d in result["permission_denials"]])
        answer = result.get("result")
        answer = answer.strip() if isinstance(answer, str) else ""
        return Outcome(answer or EMPTY_REPLY, session_id, ok=True, status="ok" if answer else "empty")
