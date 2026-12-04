# Checks and releases

## Checks

`.github/workflows/ci.yml` runs on every pull request to `main`, on pushes to `main`,
and on demand. Each job has a read-only token and no secrets. A first job, "Find
what to check", looks at the commit; a check whose files don't exist yet is skipped,
and a skipped job reports as passing.

- **Lint and compile the Python** (when `app/**/*.py` exists): `ruff check`,
  `ruff format --check` and `python -m compileall` on `app/`, with Python 3.13 (the
  image's) and a pinned ruff.
- **Build the image (no push)** (when `Dockerfile` exists): `docker build` for
  linux/amd64 with Buildx. Nothing is pushed.
- **Lint workflows:** `actionlint`, which also runs `shellcheck` on each `run:`
  script it finds.
- **Check Markdown links:** `lychee --offline --include-fragments` on every `*.md`
  file. Only links to files in the repo, and their `#fragments`, are checked.
  External links, such as the badges, aren't fetched, so the check doesn't depend
  on other sites being up.

Two more checks run on each pull request, each in its own workflow so it re-runs
only on the events it cares about:

- **Exactly one release label:** `.github/workflows/release-label.yml`; see
  "Releases" below.
- **Runbook for this PR:** `.github/workflows/runbook.yml` fails unless the pull
  request's own changes add or modify `docs/runbooks/NNN.md`, NNN being its number
  zero-padded to three digits. A runbook with that number already on `main`, or one
  the pull request deletes, doesn't count. It lists the changed files with `gh api`,
  so it needs no checkout and its token has only `pull-requests: read`. Dependabot's
  pull requests are exempt.

All of them fail red but only block a merge if they're required in `main`'s branch
protection (see "Repository settings").

Every action is pinned to a commit SHA, and the downloaded tools (actionlint,
lychee) to a version and sha256. Dependabot (`.github/dependabot.yml`) proposes
updates to the actions, the Python packages in `app/` and the Dockerfile's base
image monthly, each at least a week old.

## Releases

`.github/workflows/release.yml` runs on every push to `main`. It reads the latest
`vX.Y.Z` tag (other tags, or ones with leading zeros, are ignored) and bumps it:

- **patch** if the pull requests merged since that tag carry `release:patch`, or if
  the push had no labelled pull request behind it;
- **minor** or **major** if one of them carries `release:minor` or `release:major`.
  The highest label wins.

With no tag yet, it bumps from `v0.0.0`, so the first `release:minor` merge is
`v0.1.0`.

It then runs `gh release create` on the pushed commit with GitHub's generated notes
since the previous tag, and marks the release as latest. That job has
`contents: write` and `pull-requests: read`, and nothing else.

A commit is released only if it comes after the latest tag. A re-run on a commit
that's already released, or an old run finishing late, does nothing. If the latest
tag isn't on `main`'s history at all, the run fails rather than skipping, so
releases can't stop unnoticed. Runs share one concurrency group, so versions follow
push order; if several pushes land during one release, the middle ones are skipped,
and the next release's bump and notes cover them.

### The image

When a release is published and the released commit has a `Dockerfile`, a second
job in the same workflow builds it for linux/amd64 and linux/arm64 and pushes

- `ghcr.io/mccarthycode/aipi-claude-mcp:X.Y.Z`
- `ghcr.io/mccarthycode/aipi-claude-mcp:X.Y`
- `ghcr.io/mccarthycode/aipi-claude-mcp:latest`

with OCI labels linking it to this repo and commit. It has `contents: read` and
`packages: write`. It's a job in the release workflow, not a workflow triggered by
the release, because a release made with the workflow's own token doesn't start
other workflows. Before the repo has a Dockerfile it's skipped, so releases carry
no image.

If the image job fails after the release was published, use **Re-run failed jobs**
on that run. Re-running the whole workflow won't push the image, because the
release job sees the commit already released and stops.

### Releasing by hand

To release by hand, or to pick the bump for a push that had no pull request, run
**Release** from the Actions tab (Run workflow, branch `main`) and choose `patch`,
`minor` or `major`; `auto` reads the labels as a push would. It releases the head of
`main` if that isn't released yet, and pushes its image if there's a Dockerfile.

## Repository settings

These live in GitHub, not in the repo:

- **Labels** `release:patch`, `release:minor` and `release:major`, for the release
  workflow and the release-label check. Dependabot's config refers to
  `release:patch`, so it must exist.
- **Required status checks** on `main`: "Exactly one release label" and "Runbook
  for this PR" at least, and the CI jobs if they should block merges too.
- **The package's visibility.** The first push creates
  `ghcr.io/mccarthycode/aipi-claude-mcp`. If GitHub creates it as private, make it
  public in the package's settings so it can be pulled without logging in.
