# The monthly email

A monthly stock take of Australian merger review, written for the reader who
doesn't want the deal list: partners and general counsel more than the
associates who already use the site day to day. The weekly digest stays what
it is, what happened this week, fresh and tight. The monthly says what the
month added up to.

Nothing sends it on a schedule. The workflow is manual and a dry run unless
you say otherwise.

## What's in an issue

In order, top to bottom:

1. **The month in brief.** Three or four points a partner can take away. Hand
   written (`takeaways`); without them, the generator's own findings stand in,
   so an issue nobody wrote anything for still says something.
2. **At a glance.** Four figures for the month, each with its change on the
   month before: notifications filed, the Phase 1 median, waivers decided and
   declined, and referrals to Phase 2. Under them, the calendar year so far.
3. **In focus.** One story, hand written. Optional.
4. **One chart.** Twelve months of bars, the month itself in green, with a
   reference figure. Drawn as table cells, so it shows in Outlook and needs no
   image hosting.
5. **Coming up.** Phase 2 milestones, notices of competition concerns,
   public benefit dates and Tribunal and Federal Court hearings from the day
   the issue is built, and a count of Phase 1 decisions due in the next month.
6. **On the site.** One feature of the site, on the weekly's promo card.
7. **Did you know?** One line. Optional.

## Where the pieces live

| File | What it holds |
|------|---------------|
| `data/processed/monthly_email.json` | The hand-written parts, one entry per issue keyed by the month it covers (`2026-11`): `takeaways`, `story`, `feature`, `chart`, `subject`, `preheader`, `did_you_know`. Every field is optional. Its `_README` key documents each one |
| `data/processed/monthly_email_features.json` | Every "On the site" card the email can show, by id, and a `rotation` naming the default card for each calendar month. An issue's own `feature` overrides the rotation; an unknown id fails the build |
| `scripts/generate/generate_monthly_email.py` | Builds an issue from the committed generated data (`mergers/list.json`, `analysis.json`, `phase2.json`, `upcoming-events.json`) and the two files above, into `data/monthly-email/issue-YYYY-MM.json` (gitignored) |
| `scripts/send_monthly_email.py` | Draws the issue as HTML and text, in the weekly's style and with its helpers, and sends it as a Resend broadcast, or writes a preview |
| `.github/workflows/send-monthly-email.yml` | Builds and sends (or previews) from GitHub. Manual only |

Months are Sydney months, and every figure is one the site is already
serving: the issue reads the generated files, not the raw register.

## Writing an issue

1. Add an entry for the month to `data/processed/monthly_email.json`. Start
   from the generated findings: build the issue once with no entry and read
   its `findings` for the figures. Markdown supports `**bold**`, `*italic*`
   and `[links](/mergers/MN-01016)`; a link that starts with `/` goes to
   mergers.fyi.
2. Pick the feature (or leave it to the rotation) and the chart:
   `turnaround` (Phase 1 medians), `waiver_turnaround` or `filings`.
3. Preview it:

   ```bash
   python -m scripts.generate.generate_monthly_email --month 2026-11
   DRY_RUN=true python -m scripts.send_monthly_email --month 2026-11
   # HTML in /tmp/monthly_email_preview.html, text version on stdout
   ```

4. Push, then run **Send Monthly Email** from Actions: a dry run first (its
   artifact holds the issue and the HTML), then a test send, then production.

## Sending

Production sends to the weekly digest's own segment (`RESEND_AUDIENCE_ID`),
scoped to the **Monthly insights** [Resend Topic](https://resend.com/docs/dashboard/topics/introduction)
(the `RESEND_MONTHLY_TOPIC_ID` secret). There is one list of
readers; the topic decides which of them want the monthly. Resend skips every
contact in the segment not subscribed to the topic, and its unsubscribe page
lists the topic, so a reader can drop the monthly and keep the weekly. (The
weekly is scoped the same way, to the opt-in **Weekly digest** topic, in
`RESEND_WEEKLY_TOPIC_ID`.)

The topic was created with an **opt-out default**, which Resend cannot change
later: a contact receives the monthly only once subscribed to the topic, in
the dashboard (Contacts, bulk edit, *Subscribe to Topics*) or through the
contact topics API. A production send to a segment where nobody has
subscribed goes to nobody. The topic is public, so every reader also sees it
on the unsubscribe page and can opt in there.

`AUDIENCE=test` sends to `RESEND_TEST_AUDIENCE_ID`, scoped to the same topic,
so a test proves the scoping as well: subscribe the test contacts to the
topic, or the test reaches no one. Neither audience falls back to the other.
Nothing is sent unless the topic is there. A send stops, before anything is
created in Resend, if the `RESEND_MONTHLY_TOPIC_ID` secret is missing or empty
or if Resend doesn't have a topic with that ID (deleted, mistyped, or an API
key that can't read it). Once the broadcast draft is created, it is read back
and sent only if Resend stored it with that topic; otherwise the draft is left
unsent for you to delete. The weekly is checked the same way against
`RESEND_WEEKLY_TOPIC_ID`.

A test send's subject starts `[TEST]`. The workflow's defaults are a dry run
to the test audience, so a run started without changing anything sends
nothing.
