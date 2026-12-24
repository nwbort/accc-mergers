# Push notifications (ntfy)

Several workflows in this repo open something a human has to look at — a review
PR full of candidate related mergers, a candidate party grouping, a tracking
issue. GitHub will email about all of them, but that mailbox also carries every
pipeline commit and every dependabot bump, so the ones that actually need a
decision get lost.

[ntfy](https://ntfy.sh) is the escape hatch: the workflow POSTs a message to a
topic, and the ntfy Android/iOS app subscribed to that topic shows it as a push
notification. No account, no server to run.

## Setup

1. Install the ntfy app ([Android](https://play.google.com/store/apps/details?id=io.heckel.ntfy),
   [iOS](https://apps.apple.com/us/app/ntfy/id1625396347), or
   [the web app](https://ntfy.sh/app)).
2. Pick a topic name and subscribe to it in the app. **Make it long and
   unguessable** — something like `accc-mergers-a7f3c1d9b2` rather than
   `accc-mergers`. On the public ntfy.sh server the topic name is the only
   access control there is: anyone who knows it can read your notifications
   *and* publish to them.
3. Add it to the repo as a secret named `NTFY_TOPIC`
   (Settings → Secrets and variables → Actions → New repository secret).

That is the whole setup. Two optional extras:

| Name | Kind | Purpose |
|------|------|---------|
| `NTFY_TOPIC` | secret | The topic to publish to. **Without it every notification is skipped** — the workflows still run and still open their PRs. |
| `NTFY_TOKEN` | secret | Bearer token for a [reserved or protected topic](https://docs.ntfy.sh/publish/#authentication). Not needed for an ordinary public ntfy.sh topic. |
| `NTFY_SERVER` | variable | Base URL of a self-hosted ntfy instance. Defaults to `https://ntfy.sh`. |

A missing `NTFY_TOPIC` is a skip, not a failure, so forks and anyone
re-running these workflows without the secret get the same behaviour as before
this existed. A delivery that is attempted and fails logs a warning and lets
the run continue — a data pipeline should not go red because a phone could not
be reached.

## What sends a notification

| Trigger | Priority | Notes |
|---------|----------|-------|
| Duplicate events review PR opened, or updated with new duplicates | default (3) | `pipeline.yml` |
| Related mergers review PR opened, or updated with new candidates | default (3) | `pipeline.yml` |
| Related parties review PR opened, or updated with new candidates | default (3) | `pipeline.yml` |
| Exact-match waiver refile auto-merged into `main` | 4 (bypasses batching) | `pipeline.yml` — this one merged itself without review |
| High-confidence related parties auto-merged into `main` | 4 (bypasses batching) | `pipeline.yml` — likewise |
| Missing notification dates PR opened, or updated with new candidates | default (3) | `pipeline.yml` |
| A watchlisted merger changed | default (3) | `pipeline.yml` — see [Watchlist](#watchlist) below |
| New `missing-questionnaire`, `missing-waiver-determination`, `missing-determination` or `missing-party-description` tracking issue(s) | default (3) | `pipeline.yml`, via `.github/actions/tracking-issues` — only for newly created issues |
| New or reopened `unparsed-page` issue(s): a stored matter page the pipeline can't parse, so the matter has stopped updating | default (3) | `pipeline.yml`, via the same action. One issue for the lot past five pages. Unlike the others it reopens if the page breaks again; close it *as not planned* to dismiss it |
| A milestone's LinkedIn share link, ready to post by hand | default (3) | `post-milestones.yml` — see [linkedin.md](linkedin.md) |
| The pipeline's chained retries ran out (rebase conflict or failed push to `main` on the last retry, or the retry run could not be dispatched) | 4 (bypasses batching) | `pipeline.yml` — the intermediate retries stay silent; this run's data waits for the next scheduled run |

Tapping a notification opens the PR (or, for an auto-merge, its
`needs-verification` issue; for a tracking issue, the open issues with that
label; for a share link, the matter's page).

### Why "or updated with new candidates" and not "or updated"

`pipeline.yml` runs four or five times a weekday (plus once per push to
`main`), and each run re-detects everything the open review PRs are already
carrying — an unmerged suggestion is, by definition, still a valid suggestion.
Notifying on every refresh would mean five identical pushes a day for one
finding.

This is also why the missing-notification-date detector carries its previous
suggestion forward (see [deployment.md](deployment.md#the-four-detectors)):
its default is *today*, so re-deriving it would change the suggested date at
every UTC midnight, moving the fingerprint and re-notifying daily for a
candidate nobody had acted on.

So `.github/actions/detection-pr` fingerprints the suggestions themselves: the
content lines the fix branch adds to or removes from its base, hashed. It parks
that hash in an HTML comment at the bottom of the PR body
(`<!-- detection-fingerprint: … -->`, invisible when rendered) and compares
against it on the next run. A push goes out when the PR is newly opened or when
the fingerprint moved — i.e. when there is genuinely something new in it.

The fingerprint deliberately covers only the suggested *lines*, not the branch
tip. The fix branches are rebuilt from the latest `main` on every run, so their
tree moves whenever `main`'s copy of the data file moves — which for
`mergers.json` is every pipeline run, and would make every run look "new".

## Watchlist

Track specific matters and get a push when one changes at all. Add a repo
secret `WATCHLIST_MATTER_IDS` — comma-separated matter IDs, e.g.
`MN-40039, MN-45024`. Nothing else to do; `pipeline.yml` picks it up on the
next run.

| Name | Kind | Purpose |
|------|------|---------|
| `WATCHLIST_MATTER_IDS` | secret | Matter IDs to watch. Missing or empty disables the feature. |
| `WATCHLIST_NTFY_TOPIC` | secret | Optional separate ntfy topic. Falls back to `NTFY_TOPIC`. |
| `WATCHLIST_NTFY_TOKEN` | secret | Optional token to go with `WATCHLIST_NTFY_TOPIC`. Falls back to `NTFY_TOKEN`. |

## Adding a notification somewhere else

`.github/actions/ntfy` is a plain composite action; wire it into any workflow:

```yaml
      - name: Notify (ntfy)
        if: steps.something.outputs.worth_knowing == 'true'
        uses: ./.github/actions/ntfy
        with:
          topic: ${{ secrets.NTFY_TOPIC }}
          token: ${{ secrets.NTFY_TOKEN }}
          server: ${{ vars.NTFY_SERVER || 'https://ntfy.sh' }}
          title: Deployment over the file cap
          message: The next Pages upload will be refused.
          tags: warning
          priority: '5'
          click: ${{ github.server_url }}/${{ github.repository }}/issues
```

The three `topic`/`token`/`server` lines are boilerplate on every call —
secrets are not visible inside a composite action, so they have to be passed
in explicitly.

Inputs: `topic`, `message` (required), `title`, `tags` (comma-separated;
[emoji shortcodes](https://docs.ntfy.sh/emojis/) render as the notification's
icon), `priority` (1–5), `click` (URL opened on tap), `actions` (raw JSON array
of [action buttons](https://docs.ntfy.sh/publish/#action-buttons)), `server`,
`token`.

Candidates worth considering if the current set proves too quiet:
`check-deploy-assets.yml`'s two tracking issues (both guard failures that
otherwise leave every workflow green while the site silently stops updating),
and a `pipeline.yml` job failure.

Keep priority 4 and 5 for things genuinely worth interrupting for — on Android
they bypass notification batching and, at 5, vibrate insistently.
