# aipi-claude-mcp

An MCP server that lets an AiPi voice assistant ask Claude questions, using a Claude
Pro plan through headless Claude Code, and also tell the time and weather.

[![CI](https://img.shields.io/github/actions/workflow/status/McCarthyCode/aipi-claude-mcp/ci.yml?branch=main&label=CI)](https://github.com/McCarthyCode/aipi-claude-mcp/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/actions/workflow/status/McCarthyCode/aipi-claude-mcp/release.yml?branch=main&label=Release)](https://github.com/McCarthyCode/aipi-claude-mcp/actions/workflows/release.yml)
[![Latest release](https://img.shields.io/github/v/release/McCarthyCode/aipi-claude-mcp?sort=semver)](https://github.com/McCarthyCode/aipi-claude-mcp/releases/latest)
[![License](https://img.shields.io/github/license/McCarthyCode/aipi-claude-mcp)](LICENSE.txt)
[![GHCR image](https://img.shields.io/badge/ghcr.io-mccarthycode%2Faipi--claude--mcp-blue?logo=docker)](https://github.com/McCarthyCode/aipi-claude-mcp/pkgs/container/aipi-claude-mcp)
[![Python](https://img.shields.io/badge/python-3.13-blue?logo=python&logoColor=white)](https://www.python.org/downloads/)

## What it is

The AiPi's assistant can call custom MCP tools. This server gives it:

- `ask_claude`: a question answered by Claude, with web search, in a short reply
  written to be spoken aloud. Follow-up questions keep their context.
- `claude_usage`: how much of the plan's session and weekly limits is used.
- `get_weather` and `get_time`.

It runs in Docker, speaks MCP's streamable HTTP transport at `/mcp` behind a bearer
token, and is reached from the internet through its own Tailscale node with Funnel.

## Status

Early. This repo so far has its CI, releases and docs. The server itself, its
Dockerfile and its setup guide, `docs/server.md`, arrive in #2.

## How releases work

Every pull request to `main` carries exactly one of the labels `release:patch`,
`release:minor` or `release:major`. When it merges, the Release workflow bumps the
latest `vX.Y.Z` tag by that part, publishes a GitHub release with generated notes,
and, once the repo has a Dockerfile, pushes the image as
`ghcr.io/mccarthycode/aipi-claude-mcp` with the tags `X.Y.Z`, `X.Y` and `latest`.
[docs/releases.md](docs/releases.md) has the details, including how to release by
hand.

## Contributing and security

- [CONTRIBUTING.md](CONTRIBUTING.md): branches, labels, runbooks and the CI checks.
- [SECURITY.md](SECURITY.md): supported versions and how to report a vulnerability
  privately.

## License

MIT; see [LICENSE.txt](LICENSE.txt).
