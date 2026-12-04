# Security policy

## Supported versions

Only the latest minor release gets security fixes. Run the newest
`ghcr.io/mccarthycode/aipi-claude-mcp` image, or the `latest` tag.

## Reporting a vulnerability

Report it privately through GitHub's
[security advisories](https://github.com/McCarthyCode/aipi-claude-mcp/security/advisories/new)
for this repo, not in a public issue or pull request. Include what you found, how to
reproduce it, and what an attacker could do with it. You'll get a reply within a
week.

## Scope

In scope:

- **The bearer-token endpoint.** Everything the server serves except `/healthz`
  must require the token: `/mcp` and `/usage.json`. A way around the check, a timing
  leak, or the token showing up in logs or responses is in scope.
- **Funnel exposure.** The server is reachable from the internet through Tailscale
  Funnel. Anything that lets an unauthenticated caller reach more than `/healthz`,
  or reach other nodes on the tailnet, is in scope.
- **What Claude can do.** Questions are answered by headless Claude Code with web
  search only. A prompt that gets it to run commands, read or write files, or use
  any other tool is in scope.
- **Secrets in `.env`.** The bearer token, the Claude Code OAuth token and the
  Tailscale auth key live in `.env`, which is never committed or built into the
  image. A way to read them through the server, the image or the logs is in scope.

Out of scope: the AiPi device and its cloud console, Tailscale, Anthropic's
services, and attacks that need someone who already holds the bearer token or shell
access to the Docker host.
