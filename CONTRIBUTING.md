# Contributing

## Branches and pull requests

Work on a branch and open a pull request to `main`. Nothing is pushed to `main`
directly, and only the maintainer merges.

Each pull request needs:

- **Exactly one release label, if it changes code:** `release:patch` for fixes and
  dependency updates, `release:minor` for new features, `release:major` for changes
  that break existing setups (an environment variable renamed, a tool removed). The
  merge releases the next version by that part; see
  [docs/releases.md](docs/releases.md).

  A docs-only pull request, where every changed file is a Markdown file, is under
  `docs/`, or is the license, needs no label: merging it releases nothing and builds
  no image. Anything else counts as code, including `.github/`, the Dockerfile,
  `app/` and compose files. `.github/scripts/docs_only.sh` is the one definition both
  workflows use; to see how a change is classified, run
  `git diff --name-only --no-renames origin/main... | .github/scripts/docs_only.sh`
  (exit 0 means docs-only).
- **Its own runbook** at `docs/runbooks/NNN.md`, where NNN is the pull request's
  number zero-padded to three digits (PR 7 → `docs/runbooks/007.md`). It says what
  changed, how it was tested, and anything the maintainer has to do by hand. Describe
  test environments by platform and toolchain (for example "Linux, Docker 29"), never
  by host or user names, home paths or tailnet names.

Dependabot's pull requests get `release:patch` automatically and don't need a
runbook.

## Checks

These run on every pull request; [docs/releases.md](docs/releases.md) describes each.

| Check | What it needs |
|---|---|
| Lint and compile the Python | `ruff check`, `ruff format --check` and `python -m compileall` clean on `app/` and `.github/scripts/` |
| Build the image (no push) | `docker build .` succeeds |
| Lint workflows | `actionlint` clean |
| Check Markdown links | every link to a file in the repo, and its `#fragment`, resolves |
| Exactly one release label | see above; passes for docs-only pull requests |
| Runbook for this PR | see above |

One more workflow, **Policy check**, checks once a month that Anthropic's published
pages still say what our plans-and-terms docs rely on. It's advisory, not a required
check; a failure means a policy page changed, not that your change broke something.
See [docs/policy-check.md](docs/policy-check.md), which also says how to update its
manifest.

To run them locally:

```sh
ruff check app .github/scripts && ruff format --check app .github/scripts && python -m compileall -q app .github/scripts
docker build .
docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.12
docker run --rm -v "$PWD:/input" -w /input lycheeverse/lychee:0.24.2 --offline --include-fragments './**/*.md'
```

## Commits

Write the subject in the imperative ("Add the weather tool", not "Added …"), keep it
under about 72 characters, and explain the why in the body when it isn't obvious.
Keep unrelated changes in separate commits.

## Security

Report vulnerabilities privately; see [SECURITY.md](SECURITY.md). Never commit a
`.env` file, tokens or keys.
