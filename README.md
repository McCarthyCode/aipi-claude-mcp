# AiPi Claude MCP

An MCP server that lets an AiPi voice assistant ask Claude questions, using your own
Claude subscription through headless Claude Code, and also tell the time and weather.
For one person's own use; see [Plans and terms](docs/server.md#plans-and-terms).

[![CI](https://img.shields.io/github/actions/workflow/status/McCarthyCode/aipi-claude-mcp/ci.yml?branch=main&label=CI)](https://github.com/McCarthyCode/aipi-claude-mcp/actions/workflows/ci.yml)
[![Release status](https://img.shields.io/github/actions/workflow/status/McCarthyCode/aipi-claude-mcp/release.yml?branch=main&label=release%20status)](https://github.com/McCarthyCode/aipi-claude-mcp/actions/workflows/release.yml)
[![Latest release](https://img.shields.io/github/v/release/McCarthyCode/aipi-claude-mcp?sort=semver&label=latest%20release)](https://github.com/McCarthyCode/aipi-claude-mcp/releases/latest)
[![License](https://img.shields.io/github/license/McCarthyCode/aipi-claude-mcp)](LICENSE.txt)
[![GHCR image](https://img.shields.io/badge/ghcr.io-mccarthycode%2Faipi--claude--mcp-blue?logo=docker)](https://github.com/McCarthyCode/aipi-claude-mcp/pkgs/container/aipi-claude-mcp)
[![Python](https://img.shields.io/badge/python-3.15-blue?logo=python&logoColor=white)](https://www.python.org/downloads/)

## What it is

The AiPi's assistant can call custom MCP tools. This server gives it:

- `ask_claude`: a question answered by Claude, with web search, in a short reply
  written to be spoken aloud. Follow-up questions keep their context.
- `claude_usage`: how much of your plan's usage limits is used.
- `get_weather` and `get_time`.

It runs in Docker, speaks MCP's streamable HTTP transport at `/mcp` (and the older
SSE transport at `/sse`) behind a bearer token, and is reached from the internet
through its own Tailscale node with Funnel.

## Status

Early. Setup, the tools, `/usage.json` and the AiPi form values are in
[docs/server.md](docs/server.md).

## How releases work

Versions follow [Semantic Versioning 2.0.0](https://semver.org/):

> Given a version number MAJOR.MINOR.PATCH, increment the:
>
> 1. MAJOR version when you make incompatible API changes
> 2. MINOR version when you add functionality in a backward compatible manner
> 3. PATCH version when you make backward compatible bug fixes
>
> Additional labels for pre-release and build metadata are available as extensions
> to the MAJOR.MINOR.PATCH format.

Here the "API" is what a deployment depends on: the MCP tools and their parameters,
`/usage.json`, and the environment variables in `.env`. This repo doesn't use
pre-release or build labels.

Every pull request to `main` that changes code carries exactly one of the labels
`release:patch`, `release:minor` or `release:major`. When it merges, the Release
workflow bumps the latest `vX.Y.Z` tag by that part, publishes a GitHub release with
generated notes, and, once the repo has a Dockerfile, pushes the image as
`ghcr.io/mccarthycode/aipi-claude-mcp` with the tags `X.Y.Z`, `X.Y` and `latest`.

Docs-only changes (Markdown files, anything under `docs/`, and the license) don't
need a label, and merging them releases nothing and builds no image. They ship with
the next code release. [docs/releases.md](docs/releases.md) has the details,
including how to release by hand.

## Contributing and security

- [CONTRIBUTING.md](CONTRIBUTING.md): branches, labels, runbooks and the CI checks.
- [SECURITY.md](SECURITY.md): supported versions and how to report a vulnerability
  privately.

## License

MIT; see [LICENSE.txt](LICENSE.txt).
