# Policy check

`docs/server.md` ("Plans and terms", added in #2) tells you which Claude plans can run
this server and what Anthropic's terms allow. Those facts come from Anthropic's
published pages, which change. The **Policy check** workflow
(`.github/workflows/policy-check.yml`) checks once a month that each page still says
what our docs rely on.

It's **advisory**: it isn't a required check, and it never blocks a merge. A failure
doesn't mean the code is broken. It means a page changed: re-read the policies, then
update `docs/server.md` and the manifest.

## What it checks

`.github/policy-claims.json` lists each source page with:

- `url`: the page to fetch. Use the URL the page ends up at after redirects. For
  Claude Code's docs, use the page's `.md` export (for example
  `https://code.claude.com/docs/en/setup.md`): it's the same text, smaller, and
  doesn't depend on the site's HTML.
- `phrases`: short, exact quotes from the page that our docs rely on.
- `supports`: the doc section that depends on them.
- `claim`: what our docs say, in one line, so a reader knows what to re-check.

Today it covers Claude Code's plan requirement and that Free doesn't include it, the
`claude setup-token` plan requirement and its wording for scripts and CI, usage
limits shared with claude.ai and which plans have which limits, the Consumer Terms
on sharing credentials, and the Usage Policy on routing requests through consumer
subscriptions.

`.github/scripts/check_policies.py` (Python standard library only) fetches each page
over HTTPS with a descriptive User-Agent, a 30-second timeout and three attempts,
reduces it to text, and checks each phrase is in it. Matching ignores case,
whitespace (including a space before closing or after opening punctuation),
curly versus straight quotes, dash kinds, inline markup such as bold or links,
and Markdown syntax, so a phrase copied from the page in a browser matches and a
reformatted page still matches; any change of words doesn't. It writes a table of
every phrase (found or missing) to the run's summary and exits non-zero if a phrase
is missing or a page couldn't be fetched. The summary reports those separately: a
fetch failure isn't a policy change, so re-run later, or fix the URL if the page
moved. A page where none of its phrases match (when it has more than one) is listed
too: that's more often a bot challenge, an empty page or a site rewrite than a
policy change, so open it before changing docs. A URL that now redirects somewhere
else is a notice, not a failure, and the summary lists the new URL to use.

It fetches only those public pages. It never calls a Claude or Anthropic API and
uses no key or token.

## When it runs

- **Monthly**, at 07:17 UTC on the 1st.
- **On every pull request and push to `main`**, but once a month has passed, these
  stop in seconds with "already checked in YYYY-MM".
- **By hand**: Actions → Policy check → Run workflow. Tick **force** to check even if
  this month already passed.

The month is recorded in the Actions cache (key `policy-check-YYYY-MM`) after a
passing check on `main`: the scheduled run, a push, or a run by hand on `main`. A
pull request's run, or a run by hand on another branch, never records it. Later
runs that month find the key and skip the check, except when:

- **force** is ticked, or
- the change touches what's checked: `.github/policy-claims.json`,
  `.github/scripts/check_policies.py`, the workflow itself or `docs/server.md`.
  Those always run the check for real.

To check again in the same month without force, delete the month's cache entry
(Actions → Caches).

GitHub evicts cache entries that go unused for 7 days, so the record can vanish
mid-month. The next run then checks for real and records the month again; that's
safe, just not a skip.

## Run it locally

```sh
python3 .github/scripts/check_policies.py
```

## When it fails

1. Open the run's summary and find each **missing** phrase and its page.
2. Read the page. Did the policy change, or only the wording?
3. If the policy changed, update the section of `docs/server.md` named in
   `supports`, and say so in your pull request's runbook.
4. Update the manifest: replace the phrase with the page's new wording (short and
   exact), and the `checked` date at the top. To see the text the script matches
   against, run

   ```sh
   python3 .github/scripts/check_policies.py --dump <url>
   ```

5. Open a pull request. Because it changes the manifest, its Policy check runs for
   real and should pass.

If a page moved, update its `url` in the manifest and the link in
`docs/server.md`.
