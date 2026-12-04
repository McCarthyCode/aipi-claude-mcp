"""Plan and context usage, cached from real Claude Code calls.

Every `claude -p --output-format stream-json --verbose` run emits a `rate_limit_event`
whose `rate_limit_info.unifiedWindows` holds the plan's five-hour ("session") and
seven-day ("weekly") utilization. The final `result` event carries token usage and the
model's context window. Neither is a documented interface, so every field is read
defensively and anything missing is reported as unknown. Nothing here polls: the values
change only when ask_claude makes a real call.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any

log = logging.getLogger("aipi-claude-mcp.usage")

WINDOWS = {"session": "five_hour", "weekly": "seven_day"}


def _pct(fraction: Any) -> float | None:
    if isinstance(fraction, bool) or not isinstance(fraction, int | float):
        return None
    return round(max(0.0, min(1.0, float(fraction))) * 100, 1)


def _epoch(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        return None
    return float(value)


class UsageCache:
    """The latest plan windows and context usage, persisted so a restart keeps them."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.windows: dict[str, dict[str, Any]] = {}
        self.windows_as_of: float | None = None
        self.context: dict[str, Any] = {}
        self.context_as_of: float | None = None
        self._load()

    def _load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text())
            self.windows = data.get("windows") or {}
            self.windows_as_of = data.get("windows_as_of")
            self.context = data.get("context") or {}
            self.context_as_of = data.get("context_as_of")
        except (OSError, ValueError, AttributeError) as e:
            log.warning("ignoring unreadable usage cache: %s", e)

    def _save(self) -> None:
        if not self.path:
            return
        data = {
            "windows": self.windows,
            "windows_as_of": self.windows_as_of,
            "context": self.context,
            "context_as_of": self.context_as_of,
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".usage-")
            with os.fdopen(fd, "w") as f:
                json.dump(data, f)
            os.replace(tmp, self.path)
        except OSError as e:
            log.warning("could not save usage cache: %s", e)

    def window(self, name: str) -> dict[str, Any]:
        """A cached window, or {} once its reset time has passed: its numbers are stale
        then, and a "rejected" status no longer applies."""
        w = self.windows.get(name) or {}
        resets_at = w.get("resets_at")
        if isinstance(resets_at, int | float) and resets_at <= time.time():
            return {}
        return w

    def record_rate_limit(self, event: dict[str, Any]) -> None:
        """Store the windows from a stream-json rate_limit_event."""
        info = event.get("rate_limit_info")
        if not isinstance(info, dict):
            return
        unified = info.get("unifiedWindows")
        windows: dict[str, dict[str, Any]] = {}
        if isinstance(unified, dict):
            for name, key in WINDOWS.items():
                w = unified.get(key)
                if isinstance(w, dict):
                    windows[name] = {
                        "used_pct": _pct(w.get("utilization")),
                        "resets_at": _epoch(w.get("resetsAt")),
                        "status": w.get("status") if isinstance(w.get("status"), str) else None,
                    }
        # Older events carry only the window that is closest to its limit.
        kind = info.get("rateLimitType")
        for name, key in WINDOWS.items():
            if name not in windows and kind == key:
                windows[name] = {
                    "used_pct": _pct(info.get("utilization")),
                    "resets_at": _epoch(info.get("resetsAt")),
                    "status": info.get("status") if isinstance(info.get("status"), str) else None,
                }
        if not windows:
            log.info("rate_limit_event had no window data")
            return
        self.windows.update(windows)
        self.windows_as_of = time.time()
        self._save()

    def record_result(self, result: dict[str, Any], model: str | None) -> None:
        """Store context usage from a stream-json result event."""
        usage = result.get("usage")
        if not isinstance(usage, dict):
            return
        iterations = usage.get("iterations")
        last = iterations[-1] if isinstance(iterations, list) and iterations else usage
        if not isinstance(last, dict):
            return
        tokens = sum(
            v
            for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")
            if isinstance(v := last.get(k), int)
        )
        window = None
        model_usage = result.get("modelUsage")
        if isinstance(model_usage, dict):
            entry = model_usage.get(model) if model else None
            if not isinstance(entry, dict):
                # Fall back to the model that used the most input.
                entries = [e for e in model_usage.values() if isinstance(e, dict)]
                entry = max(entries, key=lambda e: e.get("inputTokens") or 0, default=None)
            if entry and isinstance(entry.get("contextWindow"), int) and entry["contextWindow"] > 0:
                window = entry["contextWindow"]
        if not tokens:
            return  # a failed call (for example an auth error) used nothing
        self.context = {
            "tokens": tokens,
            "window": window,
            "used_pct": round(tokens / window * 100, 1) if window else None,
        }
        self.context_as_of = time.time()
        self._save()

    def reset_context(self) -> None:
        """A new conversation starts with an empty context."""
        if self.context:
            self.context = {"tokens": 0, "window": self.context.get("window"), "used_pct": 0.0}
            self.context_as_of = time.time()
            self._save()

    def snapshot(self) -> dict[str, Any]:
        """The /usage.json body: flat integers for a small microcontroller.

        Percentages are whole numbers 0-100 and times are Unix epoch seconds. A value
        not seen yet is -1 (percentages) or 0 (times), and status is "unknown".
        """

        def pct(value: Any) -> int:
            return round(value) if isinstance(value, int | float) else -1

        def epoch(value: Any) -> int:
            return int(value) if isinstance(value, int | float) else 0

        session = self.window("session")
        weekly = self.window("weekly")
        # Not every plan has both windows (some have a weekly limit only), so one
        # known window is enough for "ok".
        if "rejected" in (session.get("status"), weekly.get("status")):
            status = "limited"
        elif session.get("used_pct") is None and weekly.get("used_pct") is None:
            status = "unknown"
        else:
            status = "ok"
        return {
            "status": status,
            "session_pct": pct(session.get("used_pct")),
            "session_reset": epoch(session.get("resets_at")),
            "weekly_pct": pct(weekly.get("used_pct")),
            "weekly_reset": epoch(weekly.get("resets_at")),
            "context_pct": pct(self.context.get("used_pct")),
            "as_of": epoch(max((t for t in (self.windows_as_of, self.context_as_of) if t), default=None)),
        }
