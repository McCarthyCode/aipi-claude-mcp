"""The four tools: spoken style at the source, speakable replies, and the call log."""

import asyncio
import json
import logging
import re
import stat
from pathlib import Path

import httpx
import pytest

import claude_cli
import places
import server

CALL_LOG = "aipi-claude-mcp.calls"


def call_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == CALL_LOG]


def fields(line: str) -> dict[str, str]:
    return dict(part.split("=", 1) for part in line.split())


@pytest.fixture
def weather(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Open-Meteo, answered locally: Chicago at minus 4."""
    forecast = {
        "current": {"temperature_2m": -4.4, "apparent_temperature": -12.0, "weather_code": 3, "wind_speed_10m": 18.2},
        "daily": {"temperature_2m_max": [1.6], "temperature_2m_min": [-9.5], "precipitation_probability_max": [40]},
    }
    geo = {
        "name": "Chicago",
        "admin1": "Illinois",
        "country": "United States",
        "country_code": "US",
        "latitude": 41.85,
        "longitude": -87.65,
        "timezone": "America/Chicago",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host.startswith("geocoding"):
            return httpx.Response(200, json={"results": [geo]})
        return httpx.Response(200, json=forecast)

    real = httpx.AsyncClient
    monkeypatch.setattr(places.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    return forecast


def test_weather_reply_is_spoken(weather: dict, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    reply = asyncio.run(server.get_weather("Chicago, IL"))
    assert reply == (
        "In Chicago, Illinois, it's minus 4 degrees with overcast skies. It feels like minus 12. "
        "Today's high is 2, and the low is minus 10. There's a 40 percent chance of rain or snow. "
        "The wind is 18 miles per hour."
    )
    [line] = call_lines(caplog)
    f = fields(line)
    assert f["tool"] == "get_weather"
    assert f["status"] == "ok"
    assert f["reply_chars"] == str(len(reply))
    assert int(f["duration_ms"]) >= 0
    assert "Chicago" not in line


def test_weather_not_found_status(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    real = httpx.AsyncClient
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={}))
    monkeypatch.setattr(places.httpx, "AsyncClient", lambda **kw: real(transport=transport, **kw))
    assert asyncio.run(server.get_weather("Nowhereville")) == "I couldn't find a place called Nowhereville."
    assert fields(call_lines(caplog)[0])["status"] == "not_found"


def test_time_reply_is_spoken(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    reply = asyncio.run(server.get_time("Europe/London"))
    assert re.fullmatch(
        r"It's (?:\d{1,2}(?::\d\d)? [ap] m|noon|midnight) in London\. It's [A-Z][a-z]+day, [A-Z][a-z]+ \d{1,2}\.",
        reply,
    ), reply
    assert fields(call_lines(caplog)[0])["status"] == "ok"


def test_spoken_time_uses_spoken_clock() -> None:
    zone = places.ZoneInfo("America/Chicago")
    now = places.datetime.now(zone).replace(hour=15, minute=5, second=0, microsecond=0)
    assert places.spoken_time(now.timestamp(), zone) == "at 3:05 p m today"


def test_usage_reply(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(server.usage, "windows", {})
    assert asyncio.run(server.claude_usage()) == (
        "I don't know the plan's usage yet. It's reported after the next question to Claude."
    )
    assert fields(call_lines(caplog)[0])["status"] == "no_data"

    windows = {"session": {"used_pct": 15.4}, "weekly": {"used_pct": 37.0}}
    monkeypatch.setattr(server.usage, "window", lambda name: windows[name])
    assert asyncio.run(server.claude_usage()) == (
        "You've used 15 percent of your five-hour limit. You've used 37 percent of your weekly limit."
    )


def fake_claude(tmp_path: Path, events: list[dict]) -> str:
    """A stand-in for the claude binary that prints stream-json events."""
    script = tmp_path / "claude"
    lines = "\n".join(json.dumps(e) for e in events)
    script.write_text(f"#!/bin/sh\ncat >/dev/null\ncat <<'EOF'\n{lines}\nEOF\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return str(script)


SECRET_QUESTION = "what is my secret plan zebra"


def test_ask_claude_reply_is_speakable_and_log_has_no_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    answer = "**Highs** of 48-56°F in Chicago, IL [1].\n\nSources:\n- [NWS](https://weather.gov)"
    events = [
        {"type": "system", "subtype": "init", "apiKeySource": "none"},
        {"type": "result", "subtype": "success", "is_error": False, "result": answer, "session_id": "s1"},
    ]
    monkeypatch.setattr(claude_cli, "CLAUDE_BIN", fake_claude(tmp_path, events))
    monkeypatch.setattr(claude_cli, "WORKDIR", str(tmp_path))
    reply = asyncio.run(server.ask_claude(SECRET_QUESTION, new_conversation=True))
    assert reply == "Highs of 48 to 56 degrees in Chicago, Illinois."
    [line] = call_lines(caplog)
    assert fields(line) == {"tool": "ask_claude", "status": "ok", "duration_ms": fields(line)["duration_ms"],
                            "reply_chars": str(len(reply))}  # fmt: skip
    for record in caplog.records:
        text = record.getMessage()
        assert "zebra" not in text and "Highs" not in text and "sk-ant" not in text


def test_ask_claude_failure_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(claude_cli, "CLAUDE_BIN", fake_claude(tmp_path, []))
    monkeypatch.setattr(claude_cli, "WORKDIR", str(tmp_path))
    assert asyncio.run(server.ask_claude(SECRET_QUESTION, new_conversation=True)) == claude_cli.UNREACHABLE_REPLY
    assert fields(call_lines(caplog)[-1])["status"] == "no_result"


def test_exception_is_logged_and_raised(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)

    async def boom(location: str) -> str:
        raise RuntimeError("Chicago")

    monkeypatch.setattr(places, "get_weather", boom)
    with pytest.raises(RuntimeError):
        asyncio.run(server.get_weather("Chicago"))
    [line] = call_lines(caplog)
    assert fields(line)["status"] == "exception:RuntimeError"
    assert "Chicago" not in line


def test_unspeakable_reply_falls_back_to_the_text(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    async def only_sources(location: str) -> str:
        return "Sources:"

    monkeypatch.setattr(places, "get_weather", only_sources)
    assert asyncio.run(server.get_weather("x")) == "Sources:"
    assert fields(call_lines(caplog)[0])["status"] == "unspeakable"
