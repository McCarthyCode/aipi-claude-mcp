#!/usr/bin/env python3
"""Check that Anthropic's published pages still say what our docs rely on.

Reads .github/policy-claims.json, fetches each source page over plain HTTPS,
reduces it to normalized text, and checks that each quoted phrase is still in
it. See docs/policy-check.md.

Standard library only. It fetches the listed public pages and nothing else: it
never calls a Claude or Anthropic API and never uses a key or token.

Exit status: 0 when every phrase was found; 1 when a phrase is missing or a page
couldn't be fetched (the summary lists the two separately); 2 for a bad manifest
or bad arguments.

    python3 .github/scripts/check_policies.py                 # check everything
    python3 .github/scripts/check_policies.py --dump URL      # print a page's normalized text
"""

from __future__ import annotations

import argparse
import html
import http.client
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

DEFAULT_MANIFEST = Path(__file__).resolve().parent.parent / "policy-claims.json"
USER_AGENT = "aipi-claude-mcp-policy-check/1.0 (+https://github.com/McCarthyCode/aipi-claude-mcp)"
TIMEOUT_SECONDS = 30
ATTEMPTS = 3
MAX_BYTES = 8 * 1024 * 1024

# Elements whose content is never page text.
SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "head"}
# Inline elements sit inside a run of text ("<b>plan</b>, there"), so they don't
# separate words. Every other tag does, and becomes a space.
INLINE_TAGS = {
    "a", "abbr", "b", "bdi", "bdo", "cite", "code", "data", "dfn", "em", "i",
    "kbd", "mark", "q", "s", "samp", "small", "span", "strong", "sub", "sup",
    "time", "u", "var", "wbr",
}  # fmt: skip


class _TextExtractor(HTMLParser):
    """Collects the visible text of an HTML page, with a space wherever a
    block-level tag starts or ends."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in SKIP_TAGS:
            self.skip_depth += 1
        self._separate(tag)

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        self._separate(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP_TAGS and self.skip_depth:
            self.skip_depth -= 1
        self._separate(tag)

    def _separate(self, tag: str) -> None:
        if tag not in INLINE_TAGS:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.skip_depth:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    parser = _TextExtractor()
    parser.feed(markup)
    parser.close()
    return "".join(parser.parts)


def markdown_to_text(markdown: str) -> str:
    """Drops the Markdown syntax that can sit inside a sentence."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", markdown)  # [text](url) -> text
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!&])", r"\1", text)  # backslash escapes
    text = re.sub(r"[*`]", "", text)  # emphasis and code spans
    return text


_PUNCTUATION = str.maketrans(
    {
        "\u2018": "'",  # curly single quotes and apostrophes
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u2032": "'",
        "\u201c": '"',  # curly double quotes
        "\u201d": '"',
        "\u201e": '"',
        "\u2033": '"',
        "\u2010": "-",  # hyphens and dashes
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u00ad": None,  # soft hyphen
        "\u200b": None,  # zero-width space
    }
)


def normalize(text: str) -> str:
    """Folds the differences that don't change meaning: compatibility forms,
    curly quotes, dash kinds, whitespace (including any before closing or after
    opening punctuation, which markup can leave) and case."""
    text = unicodedata.normalize("NFKC", text).translate(_PUNCTUATION)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r" ([,.;:!?)\]])", r"\1", text)
    text = re.sub(r"([(\[]) ", r"\1", text)
    return text.strip().casefold()


class FetchError(Exception):
    pass


class ManifestError(Exception):
    pass


def fetch(url: str) -> tuple[str, str]:
    """Returns the page's normalized text and its URL after redirects. Retries
    timeouts, connection and read errors, 429 and 5xx; any other HTTP error, or
    a body that can't be decoded, fails at once."""
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/markdown, text/html;q=0.9, text/plain;q=0.8",
        },
    )
    last_error = ""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                body = response.read(MAX_BYTES + 1)
                if len(body) > MAX_BYTES:
                    raise FetchError(f"larger than {MAX_BYTES} bytes")
                # read(n) returns a cut-off body without complaint; compare it
                # with the length the server announced, and retry if it's short.
                expected = response.headers.get("Content-Length", "")
                if expected.isdigit() and len(body) < int(expected):
                    raise http.client.IncompleteRead(body, int(expected) - len(body))
                charset = response.headers.get_content_charset() or "utf-8"
                content_type = response.headers.get_content_type()
                final_url = response.geturl()
            try:
                raw = body.decode(charset, errors="replace")
            except LookupError:  # an encoding Python doesn't know
                raise FetchError(f"unknown charset {charset!r}") from None
            if content_type == "text/html":
                text = html_to_text(raw)
            else:
                text = html.unescape(raw)
            return normalize(markdown_to_text(text)), final_url
        except urllib.error.HTTPError as error:
            last_error = f"HTTP {error.code}"
            if error.code != 429 and error.code < 500:
                break
        except urllib.error.URLError as error:
            last_error = str(error.reason)
        # Timeouts, resets and other socket errors, and a truncated or malformed
        # response (http.client.IncompleteRead and friends).
        except (OSError, http.client.HTTPException) as error:
            last_error = f"{type(error).__name__}: {error}"
        if attempt < ATTEMPTS:
            time.sleep(5 * attempt)
    raise FetchError(f"{last_error} after {attempt} attempt(s)")


def load_manifest(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:  # json.JSONDecodeError is a ValueError
        raise ManifestError(str(error)) from error
    sources = data.get("sources") if isinstance(data, dict) else None
    if not isinstance(sources, list) or not sources:
        raise ManifestError("'sources' must be a non-empty list")
    for index, source in enumerate(sources):
        where = f"sources[{index}]"
        if not isinstance(source, dict):
            raise ManifestError(f"{where} must be an object")
        for key in ("name", "url", "supports"):
            if not isinstance(source.get(key), str) or not source[key].strip():
                raise ManifestError(f"{where}.{key} must be a non-empty string")
        if not source["url"].startswith("https://"):
            raise ManifestError(f"{where}.url must be https")
        phrases = source.get("phrases")
        if (
            not isinstance(phrases, list)
            or not phrases
            or not all(isinstance(p, str) and p.strip() for p in phrases)
        ):
            raise ManifestError(f"{where}.phrases must be a non-empty list of strings")
    return sources


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def check(sources: list[dict]) -> tuple[list[str], int, int]:
    """Returns the summary's Markdown lines and the counts of missing phrases
    and unfetchable pages."""
    rows: list[str] = []
    fetch_failures: list[str] = []
    redirects: list[str] = []
    unrecognized: list[str] = []
    missing = 0
    for source in sources:
        name, url = source["name"], source["url"]
        try:
            text, final_url = fetch(url)
        except FetchError as error:
            fetch_failures.append(f"| [{_cell(name)}]({url}) | {_cell(str(error))} |")
            print(f"::error title=Policy check: fetch failed::{name}: {url}: {error}")
            for phrase in source["phrases"]:
                rows.append(f"| {_cell(name)} | {_cell(phrase)} | not checked |")
            continue
        if final_url != url:
            # Not a failure: the page still loads. But the slug changed, so the
            # manifest and the doc's link should move to the new URL.
            redirects.append(f"| {url} | {final_url} |")
            print(
                f"::notice title=Policy check: URL redirects::{url} now redirects to"
                f" {final_url}. Update the manifest and {source['supports']} to the new URL."
            )
        found_here = 0
        for phrase in source["phrases"]:
            if normalize(phrase) in text:
                found_here += 1
                status = "found"
            else:
                status = "**missing**"
                missing += 1
                print(
                    f"::error title=Policy check: phrase missing::{name} ({url}) no longer says"
                    f' "{phrase}". Re-read it and update {source["supports"]} and the manifest.'
                )
            rows.append(
                f"| [{_cell(name)}]({final_url}) | {_cell(phrase)} | {status} |"
            )
        if not found_here and len(source["phrases"]) > 1:
            # Every phrase gone at once is more often a bot challenge, an empty
            # page shell or a rewrite than a policy change: worth a look first.
            unrecognized.append(f"| [{_cell(name)}]({final_url}) | {len(text)} |")

    lines = ["## Policy check", ""]
    if not missing and not fetch_failures:
        lines.append("Every phrase our docs rely on is still on its source page.")
    else:
        if missing:
            lines.append(
                f"**{missing} phrase(s) missing.** A page's wording changed: re-read it, "
                "then update the doc section it supports and `.github/policy-claims.json`."
            )
        if fetch_failures:
            lines.append(
                f"**{len(fetch_failures)} page(s) couldn't be fetched.** That's not a policy "
                "change; re-run later, or fix the URL if the page moved."
            )
    lines += ["", "| Source | Phrase | Result |", "|---|---|---|", *rows]
    if fetch_failures:
        lines += [
            "",
            "### Fetch failures",
            "",
            "| Source | Error |",
            "|---|---|",
            *fetch_failures,
        ]
    if unrecognized:
        lines += [
            "",
            "### Pages with no phrase found",
            "",
            (
                "None of these pages' phrases matched. Before changing docs, open the"
                " page: it may have been blocked, served without its text, or"
                " rewritten. Use `--dump <url>` to see what the script got."
            ),
            "",
            "| Source | Characters of text |",
            "|---|---|",
            *unrecognized,
        ]
    if redirects:
        lines += [
            "",
            "### Redirects",
            "",
            "These pages still load but moved; update the manifest and the docs' links.",
            "",
            "| Manifest URL | Now at |",
            "|---|---|",
            *redirects,
        ]
    return lines, missing, len(fetch_failures)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument(
        "--dump",
        metavar="URL",
        help="print URL's normalized text, to pick phrases from",
    )
    args = parser.parse_args()

    if args.dump:
        try:
            text, final_url = fetch(args.dump)
        except FetchError as error:
            print(f"fetch failed: {error}", file=sys.stderr)
            return 1
        if final_url != args.dump:
            print(f"(redirected to {final_url})", file=sys.stderr)
        print(text)
        return 0

    try:
        sources = load_manifest(args.manifest)
    except ManifestError as error:
        print(f"::error title=Policy check: bad manifest::{args.manifest}: {error}")
        return 2

    lines, missing, failed = check(sources)
    summary = "\n".join(lines) + "\n"
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(summary)
    print(summary)
    return 1 if missing or failed else 0


if __name__ == "__main__":
    sys.exit(main())
