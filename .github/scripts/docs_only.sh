#!/usr/bin/env bash
# Exits 0 if every path on stdin (one per line) is documentation, 1 otherwise.
# release.yml uses it to skip releasing docs-only changes, and
# release-label.yml to let docs-only PRs pass without a release label.
# See docs/releases.md ("Docs-only changes").
#
# Documentation is any Markdown file, anything under docs/, and the license.
# Everything else counts as code, including .github/, the Dockerfile, app/
# and compose files. Give both sides of a rename, so moving code into docs/
# still counts as code. Blank lines are ignored; with no paths at all there's
# nothing that isn't docs, so it exits 0.
set -euo pipefail

while IFS= read -r path || [ -n "$path" ]; do
  [ -n "$path" ] || continue
  case $path in
    *.md | docs/* | LICENSE*) ;;
    *)
      echo "Not docs: $path" >&2
      exit 1 ;;
  esac
done
