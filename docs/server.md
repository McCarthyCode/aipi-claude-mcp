# The MCP server

An MCP server that lets an AiPi voice assistant hand questions to Claude, using a
Claude subscription that includes Claude Code (Pro, Max, Ultra, Team or Enterprise)
instead of API credit. It runs Claude through headless
[Claude Code](https://code.claude.com/docs) with a long-lived token for your
subscription, locked down so Claude can search the web and do nothing else. It also
answers weather and time questions itself, and reports how much of your plan's usage
limits is left. It's for one person's own use: see [Plans and terms](#plans-and-terms).

It speaks MCP's Streamable HTTP transport at `/mcp` and the older SSE transport at
`/sse`, requires a bearer token, and runs as its own Tailscale node published to the
internet with Funnel, so the AiPi's cloud console can reach it.

## Tools

| Tool | What it does |
|---|---|
| `ask_claude(question, new_conversation=false)` | Sends the question to Claude and returns a short answer written to be spoken aloud. Claude can search the web. Follow-up questions keep context for 15 minutes. |
| `claude_usage()` | Says how much of your plan's usage limits (five-hour and weekly, where the plan has them) is used and when each resets, plus how full the current conversation's context is. |
| `get_weather(location="")` | Current conditions and today's high, low and chance of rain from [Open-Meteo](https://open-meteo.com/) (no key needed). Takes "Chicago, IL" or "Paris, France"; empty uses `DEFAULT_LOCATION`. |
| `get_time(timezone="")` | The local time and date, or the time in an IANA zone ("Europe/London") or a named place ("Tokyo"). |

All replies are plain sentences for text-to-speech; see [Voice output](#voice-output).

## Voice output

The AiPi's own model rephrases each reply, and its text-to-speech engine reads the
result aloud. Engines spell out symbols and abbreviations, run words together and
mispronounce numbers they don't expect, so the server makes its text as easy to say
as it can, in two places:

- **At the source.** Claude's `--system-prompt` asks for short sentences with
  contractions, no lists or markdown, numbers, dates and units written the way
  people say them, no abbreviations or symbols, and the common English form of
  hard names. The weather, time and usage replies are written the same way:
  "In Chicago, Illinois, it's minus 4 degrees with overcast skies. It feels like
  minus 12."
- **On the way out.** Every tool reply goes through `speakable()` in
  `app/speech.py`, which removes markdown, URLs (a bare link becomes its site, such
  as "irs.gov"), citations and brackets; says symbols as words ("percent",
  "degrees", "and", "plus", "equals", "about", "per", "or"); expands state and unit
  abbreviations after a place or a number ("Chicago, Illinois", "15 miles per
  hour"); turns ranges and negative numbers into "48 to 56" and "minus 5"; adds the
  missing spaces after punctuation and between numbers and words; and splits
  sentences at semicolons. It's conservative: anything that could mean two things,
  such as `12/4`, `555-1234` or a decimal, is left alone.

Times are written `3:05 p m`, with `noon` and `midnight` for 12:00, and dates as
"Thursday, December 4".

### The call log

Each tool call logs one line, so a problem heard on the device can be matched to
what the server did:

```text
INFO:aipi-claude-mcp.calls:tool=ask_claude status=ok duration_ms=6120 reply_chars=212
```

`status` is `ok` or why the reply isn't a normal answer: `timeout`, `limited`,
`auth`, `no_result`, `claude_error`, `start_failed`, `api_key`, `empty` or
`no_question` for `ask_claude`; `not_found`, `upstream_error`, `bad_data` or
`no_location` for weather and time; `no_data` for `claude_usage`; or
`exception:<type>` if the tool raised. `unspeakable` means the clean-up left
nothing, so the reply was sent unchanged. The line never has the question, the
answer, a place name or any token. See them with `docker compose logs mcp`.

## HTTP endpoints

| Path | Auth | Returns |
|---|---|---|
| `POST /mcp` | Bearer token | MCP Streamable HTTP, stateless, JSON responses. |
| `GET /sse`, `POST /messages/` | Bearer token | MCP over the legacy SSE transport, for clients that only speak SSE. |
| `GET /usage.json` | Bearer token | Plan usage and context usage (below). |
| `GET /healthz` | None | `ok`. |

Every path except `/healthz` answers `401` without `Authorization: Bearer <AIPI_MCP_TOKEN>`.

### `/usage.json`

For the AiPi firmware's progress bars on its 128×128 TFT screen (the AiPi Lite
manual gives an ESP32-S3 with a 128×128 TFT LCD). It's one flat
object of integers (plus one short string), so a small microcontroller can parse it
without a full JSON library:

```json
{"status":"ok","session_pct":15,"session_reset":1796420400,"weekly_pct":37,"weekly_reset":1796832000,"context_pct":1,"as_of":1796406802}
```

| Field | Meaning |
|---|---|
| `status` | `ok`; `limited` when a usage limit is reached; `unknown` until an `ask_claude` call reports at least one limit. |
| `session_pct` | Percent (0–100) of your plan's five-hour window used. |
| `session_reset` | When that window resets, Unix epoch seconds. |
| `weekly_pct` | Percent (0–100) of your plan's seven-day window used. |
| `weekly_reset` | When that window resets, Unix epoch seconds. |
| `context_pct` | Percent (0–100) of the model's context window the current conversation uses. It drops to 0 when a new conversation starts. |
| `as_of` | When the values were last updated, Unix epoch seconds. |

A percentage the server hasn't seen yet is `-1`, and a time is `0`. Not every plan
has both windows (verified Ultra accounts have no five-hour limit; for Team and
Enterprise, see your organization's plan), so a window your plan doesn't report
stays `-1`/`0`. `weekly_pct` is the overall seven-day limit only; it doesn't show
the separate one-model weekly limit that Max and Ultra plans also have. Once a
window's reset time passes, its cached numbers are stale, so it reads `-1`/`0`
(and `status` stops saying `limited`) until the next call refreshes it.

**Where the numbers come from.** The server never polls for usage. Every
`ask_claude` call runs `claude -p --output-format stream-json --verbose`, which
emits a `rate_limit_event` whose `rate_limit_info.unifiedWindows` carries the
five-hour and seven-day utilization and reset times; the final `result` event
carries the token counts and context window. The server caches the latest values
(in the `claude-home` volume, so they survive restarts) and serves them until the
next call. So the numbers are only as fresh as the last question, and include use
from your other Claude apps only as of then.

`unifiedWindows` is not a documented interface and may change between Claude Code
versions. That's why the image pins `CLAUDE_CODE_VERSION`: check `/usage.json`
after bumping it. If the event or a field disappears, the server keeps working and
reports `-1` and `unknown`.

## Plans and terms

Checked against Anthropic's published policies on 2026-12-04; check them again
before relying on this.

- **Which plans.** Claude Code, and so `claude setup-token`, needs a Claude
  subscription that includes it: Pro, Max, Ultra, Team or Enterprise. The Free
  plan doesn't include Claude Code. See
  [Set up Claude Code](https://code.claude.com/docs/en/setup) and
  [Authentication](https://code.claude.com/docs/en/authentication) ("Generate a
  long-lived token").
- **Shared limits.** Claude Code's usage counts against the same limits as
  claude.ai. See
  [Use Claude Code with your Pro, Max, or Ultra plan](https://support.claude.com/en/articles/11145838-using-claude-code-with-your-pro-or-max-plan).
  Pro and Max have five-hour and weekly limits. Ultra has a weekly limit, and
  verified Ultra accounts have no five-hour limit. Max and Ultra also have a
  separate weekly limit for one model. For Team and Enterprise, see your
  organization's plan and
  [Anthropic's article for Team and Enterprise members](https://support.claude.com/en/articles/11845131).
  So some `/usage.json` fields may be missing or unknown on your plan.
- **One person's own use.** The token signs in as you. The
  [Consumer Terms](https://www.anthropic.com/legal/consumer-terms) (section 2) say
  not to share your account credentials or make your account available to anyone
  else, and the [Usage Policy](https://www.anthropic.com/aup) forbids services that
  route other people's requests through consumer subscriptions. Team and
  Enterprise accounts are also under their organization's admin policies and
  commercial terms.

> **Single user only.** Run this server for yourself, on your own AiPi. Keep
> `AIPI_MCP_TOKEN` and `CLAUDE_CODE_OAUTH_TOKEN` private, and don't share the
> server, its URL or its token with anyone else.

## Billing and limits

Claude runs on your plan's usage limits, shared with your other Claude apps
(claude.ai, Claude Code, the desktop app). Nothing is billed to API credit. Each
voice question is one Claude Code turn; a web search makes it larger. `sonnet`
(the default) uses the limits more slowly than `opus`. When a limit is reached,
`ask_claude` says so and when it resets; weather and time keep working.

## The lockdown

The endpoint is public through Funnel, so Claude Code runs with as little as
possible:

- `--tools WebSearch --allowedTools WebSearch`: the only tool Claude has. No shell,
  no file reads or edits, no web fetches, no subagents; those are also listed in
  `--disallowedTools`.
- `--restricted`: also removes command-running tools and ignores user, project and
  local settings files. `--strict-mcp-config` loads no MCP servers;
  `--disable-slash-commands` turns off skills and commands.
- `--permission-mode dontAsk --permission-prompts none`: anything not allowed is
  denied without a prompt.
- `--system-prompt`: the voice instructions replace Claude Code's coding-agent
  prompt, so each question is smaller and answers stay plain spoken sentences.
- It runs in `/srv/empty`, an empty directory it can't write to, as a non-root
  user, with only `PATH`, `HOME`, `TZ`, `CLAUDE_CONFIG_DIR` and
  `CLAUDE_CODE_OAUTH_TOKEN` in its environment (the bearer token isn't passed).
- One question at a time (`Semaphore(1)`), killed after `CLAUDE_TIMEOUT_SECONDS`.
- The container has a read-only root filesystem, no capabilities and
  `no-new-privileges`. Its only writable places are `/tmp` (tmpfs) and the
  `claude-home` volume. No host paths are mounted, including `~/.claude`.
- The Claude Code binary is root-owned and can't update itself.
- **Never an API key.** Claude Code prefers `ANTHROPIC_API_KEY` over the
  subscription token and would bill the API, so the server refuses to start if
  `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` is set, never passes either to
  Claude Code, and stops a call if Claude Code reports any API key as its
  credential source.

## Setup

1. **Tailnet policy.** Add a tag and allow it to use Funnel:

   ```jsonc
   "tagOwners": { "tag:aipi-claude-mcp": ["autogroup:admin"] },
   "nodeAttrs": [ { "target": ["tag:aipi-claude-mcp"], "attr": ["funnel"] } ]
   ```

   HTTPS certificates and MagicDNS must be on for the tailnet.

2. **Auth key.** In the Tailscale admin console, create an auth key tagged
   `tag:aipi-claude-mcp` (not reusable, not ephemeral).

3. **Subscription token.** On any computer with Claude Code, signed in to your own
   Claude account (see [Plans and terms](#plans-and-terms)), run
   `claude setup-token` and copy the token it prints.

4. **Configure.**

   ```sh
   cp .env.example .env
   openssl rand -hex 32   # paste into AIPI_MCP_TOKEN
   ```

   Fill in `TS_AUTHKEY`, `CLAUDE_CODE_OAUTH_TOKEN`, `TZ` and `DEFAULT_LOCATION`.

5. **Run.** Either the released image or a local build:

   ```sh
   docker compose pull mcp && docker compose up -d   # ghcr.io image, AIPI_VERSION tag
   docker compose up -d --build                       # or build it here
   docker compose logs -f mcp
   ```

   The node joins as `aipi-claude-mcp` and serves
   `https://aipi-claude-mcp.<tailnet>.ts.net/mcp`. You can remove `TS_AUTHKEY`
   from `.env` after the first start; the node's state is kept in the
   `tailscale-state` volume.

6. **Check it.**

   ```sh
   URL=https://aipi-claude-mcp.<tailnet>.ts.net
   curl -s $URL/healthz        # ok
   curl -s -H "Authorization: Bearer $AIPI_MCP_TOKEN" $URL/usage.json
   curl -s -X POST $URL/mcp \
     -H "Authorization: Bearer $AIPI_MCP_TOKEN" \
     -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
     -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
   ```

## AiPi "Add Custom MCP" form

- **MCP Name:** `Claude`
- **MCP Description:** `Ask Claude hard questions and about current events (it can search the web), check the weather or the time, or ask how much of my Claude usage is left. Returns short spoken answers.`
- **Parameter Configuration:** the AiPi manual says custom MCPs support only SSE,
  while the console form offers both SSE and streamable. The server speaks both, so
  use the SSE variant first:

  ```json
  {
    "mcpServers": {
      "claude": {
        "url": "https://aipi-claude-mcp.<tailnet>.ts.net/sse",
        "type": "sse",
        "headers": { "Authorization": "Bearer <AIPI_MCP_TOKEN>" }
      }
    }
  }
  ```

  or, if the console accepts streamable:

  ```json
  {
    "mcpServers": {
      "claude": {
        "url": "https://aipi-claude-mcp.<tailnet>.ts.net/mcp",
        "type": "streamable",
        "headers": { "Authorization": "Bearer <AIPI_MCP_TOKEN>" }
      }
    }
  }
  ```

  With SSE, the client opens `/sse`, which names a `/messages/?session_id=…`
  endpoint for its requests; both need the `Authorization` header.

## Settings

All in `.env`; see `.env.example`.

| Variable | Default | Notes |
|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | (required) | From `claude setup-token`. |
| `AIPI_MCP_TOKEN` | (required) | At least 24 characters. |
| `AIPI_VERSION` | `latest` | Image tag to run. |
| `CLAUDE_MODEL` | `sonnet` | An alias (`sonnet`, `opus`, `haiku`) or a full model name. |
| `CLAUDE_EFFORT` | Claude Code's default | `low`…`max`. Higher is smarter, slower and uses more of the plan. |
| `CLAUDE_TIMEOUT_SECONDS` | `90` | The most one question can take, including a retry when an old conversation can't be resumed. After it, the call is killed and Claude says it took too long. |
| `CONVERSATION_TTL_SECONDS` | `900` | Idle time before follow-ups start a new conversation. |
| `TZ` | `UTC` | Local zone for `get_time` and spoken reset times. |
| `DEFAULT_LOCATION` | none | Used by `get_weather` when no place is named. |
| `WEATHER_UNITS` | `fahrenheit` | Or `celsius` (wind in km/h). |

There's one conversation at a time. Follow-ups resume it with `claude --resume`
while it's fresh; its transcript lives in the `claude-home` volume.

To change the Claude Code version, build with
`--build-arg CLAUDE_CODE_VERSION=<x.y.z>` (or edit the `Dockerfile`), then check
`/usage.json` after a question.

## Security

Everything except `/healthz` requires the bearer token, and each `ask_claude` call
spends your plan's usage, so keep the token secret and rotate it (edit `.env`,
`docker compose up -d`) if it leaks. If the subscription token leaks, revoke it from your
Claude account settings and create a new one with `claude setup-token`.
