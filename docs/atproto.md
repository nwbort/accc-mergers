# mergers.fyi in the ATmosphere

The ATmosphere is the network of applications built on the [AT
Protocol](https://atproto.com) — Bluesky is the largest, but the protocol is
general: an account is a *repo* of typed JSON records, each record belongs to a
*collection* named by a lexicon, and anything on the network can read anybody's
records without asking permission.

That makes it a good fit for this site in a way a social account alone is not.
The register is structured public data that nobody else republishes in a form a
machine can use; putting it in the ATmosphere means an Australian competition
researcher, a law firm's internal tool or somebody's weekend feed generator can
build on ACCC merger reviews without scraping mergers.fyi or the ACCC.

Four separate things live under this heading. They are independent — any one
of them works without the others — and **all four are inert until configured**,
on the same principle as the ntfy notifications: a fork or a pull-request run
has no secrets, and the pipeline must not go red because it could not reach a
social network.

| Piece | What it does | Needs |
| --- | --- | --- |
| Handle | Makes `mergers.fyi` usable as an ATProto handle | A DID in `atproto/identity.json` |
| Lexicons + matter records | Publishes the register as `fyi.mergers.matter` records | An account, an app password, one DNS record |
| Bluesky posts | Posts milestones to a feed | The above, plus an explicit switch |
| Standard.site records | Lists the quarterly reports in ATmosphere reading apps | An account, an app password, plus its own switch |

All four hang off one account, so start there.

---

## The account

All four pieces write into, or point at, one **account** — which in AT
Protocol terms is a *repo*: a signed collection of typed JSON records. Concretely,
you create one by signing up for a Bluesky account. There is no separate
"ATProto account" to make: the signup provisions the repo, hands you a
`did:plc:…` identifier, and that DID is what goes in `atproto/identity.json`.

A repo is not partitioned by application. One account holds ordinary Bluesky
posts and this site's `fyi.mergers.matter` records side by side, which is why
the Bluesky posting and the data publishing here need one account between them
rather than one each. `standard.site`'s repo is a good look at what that ends
up like in practice:

```console
$ curl -sS "https://bsky.social/xrpc/com.atproto.repo.describeRepo?repo=standard.site"
...
  app.bsky.feed.post              # ordinary Bluesky posts
  com.atproto.lexicon.schema      # the lexicons it publishes
  site.standard.document          # its own records
  sh.tangled.repo                 # a third-party app's records
```

Four things that are not obvious from the signup flow:

- **Use a new, dedicated account, not a personal one.** The app password sitting
  in CI can write anything into whatever repo it opens. Scoping that to an
  account whose only job is the site is what keeps a bug from writing 673
  records into your own repo.
- **You will sign up with a `.bsky.social` handle first**, and switch to
  `mergers.fyi` afterwards. It cannot happen the other way round: verifying the
  domain requires the site to already serve the DID of an account that exists.
  So the order is sign up → take the DID → commit it → deploy → then change the
  handle. Nothing else waits on that last step: the publishers log in by DID,
  so records and posts work before the handle switch as well as after.
- **The DID is permanent; the handle is not.** Changing the handle later breaks
  no `at://` URI, because every record is addressed by DID. That is why
  `identity.json` carries the DID and the handle is only a convenience.
- **The app password is not the login password.** Bluesky: Settings → Privacy
  and security → App passwords. One can write records and post, but cannot
  change the handle or delete the account, which is the right blast radius for
  something living in CI.

Finding the DID of an account you have just made:

```console
$ curl -sS "https://bsky.social/xrpc/com.atproto.repo.describeRepo?repo=<your>.bsky.social"
{"handle": "...", "did": "did:plc:xxxxxxxxxxxxxxxxxxxxxxxx", ...}
```

### Not using bsky.social

Nothing here assumes it. `service` in `atproto/identity.json` points at
whichever PDS holds the repo, and `login()` follows the account's DID document
to the real PDS regardless — so a self-hosted PDS (where `did:web` and full
independence live) works the same, and migrating to one later is a supported
path rather than a rewrite.

---

## 1. The handle

An ATProto handle is a domain you prove you control. Two methods exist; the
site uses the HTTPS one, because it needs no DNS access and the site already
serves static files:

```
GET https://mergers.fyi/.well-known/atproto-did
→ 200, text/plain, body: did:plc:xxxxxxxxxxxxxxxxxxxxxxxx
```

`scripts/build.sh` writes that file into the deployment, taking the DID from
`$ATPROTO_DID` if the Pages project sets one and otherwise from the tracked
`atproto/identity.json`. It is **generated, not committed**: until a DID is
configured the path simply isn't there, because a 200 carrying a DID that
resolves to nothing is worse for a resolver than a 404.

`frontend/public/_headers` pins the response to `text/plain`, which the handle
spec requires and which Pages would otherwise guess at for an extensionless
file.

### Setting it up

1. Create the account and take its DID — see [The account](#the-account)
   above, which is also where the reasons for doing it in this order are.
2. Put the DID in `atproto/identity.json` and merge. The next Pages deploy
   serves `/.well-known/atproto-did`.
3. In the Bluesky app: Settings → Handle → *I have my own domain* → enter
   `mergers.fyi` → verify. The old `.bsky.social` handle stays reserved to the
   account rather than being freed for anyone else (Bluesky changed that in
   December 2024), and existing mentions of it keep resolving.

**If verification fails on the content type**, the DNS method is the
documented alternative and does not involve this repo at all: a TXT record at
`_atproto.mergers.fyi` with the value `did=did:plc:…`. Either method is
sufficient on its own.

---

## 2. Lexicons and matter records

### The namespace

Record types are named by NSID, and an NSID's authority is a domain reversed.
`mergers.fyi` reversed is `fyi.mergers`, so **`fyi.mergers.matter` is a name
only this site can answer for** — that is the whole reason for using the site's
own domain rather than a name under somebody else's.

Two schemas live in `atproto/lexicons/`:

- **`fyi.mergers.defs`** — shared shapes: `party`, `industry`, `determination`,
  `event`, `appeal`.
- **`fyi.mergers.matter`** — one record per matter on the ACCC register.

The record key is the ACCC's own matter identifier, so a matter is addressable
without a lookup:

```
at://did:plc:xxxx/fyi.mergers.matter/MN-01016
```

which is the same bet the site makes with its URLs, and the thing that lets
anything else on the network reference one specific Australian merger review.

Records are built from the generated detail files the site itself serves
(`frontend/public/data/mergers/`), deliberately: the ATmosphere copy should say
what mergers.fyi says, so the two can never drift into two different accounts
of the register.

Two conventions worth knowing before reading a record:

- **Dates are dates.** The register publishes dates; the pipeline stores them
  as midday UTC so they survive a timezone round trip. Republishing that midday
  as a real instant would be inventing a fact, so every date-shaped field is a
  plain `YYYY-MM-DD` string. `indexedAt` is the only datetime, because it is
  the only instant we actually know.
- **`indexedAt` is a last-*changed* signal, not a heartbeat.** It only moves
  when something in the matter moved. See the digest state below.

### Publishing the schemas

`publish-lexicons.yml` does this automatically on any push to `main` that
touches `atproto/lexicons/**`, which is the point: a schema edit cannot be
merged and then forgotten. The same workflow can be dispatched by hand, with a
`dry_run` input, for the first publish or a re-run. Locally:

```bash
python -m scripts.atproto.publish_lexicons --dry-run   # validate, print the DNS record
python -m scripts.atproto.publish_lexicons             # write them to the repo
```

Schemas are published like any other record — `com.atproto.lexicon.schema`,
keyed by the NSID. Resolution then runs domain → DID → schema, and the first
hop is DNS, so this is needed once:

```
_lexicon.mergers.fyi   TXT   "did=did:plc:xxxxxxxxxxxxxxxxxxxxxxxx"
```

One record covers both NSIDs: they differ only in their final segment, so they
share an authority. `publish_lexicons` prints the exact line to add.

Note this is a *different* record from the `_atproto.mergers.fyi` one mentioned
above. `_atproto` says who owns the handle; `_lexicon` says who defines the
schemas.

### Publishing the matters

```bash
python -m scripts.atproto.publish_matters --dry-run
python -m scripts.atproto.publish_matters [--limit N] [--pause 0.2]
```

Runs are incremental. `data/processed/atproto_records.json` holds each record's
content digest as last written, so a pipeline run several times a day rewrites
only the matters that moved; matters that leave the dataset are deleted, which
keeps the collection in step with the self-pruning generated data directories.

The state file is an optimisation and nothing more — `putRecord` is an upsert,
so losing it costs one full republish and no correctness. The first run is a
full publish of every matter on the register (~670 records at the time of
writing), which is what `--limit` and `--pause` are for.

---

## 3. Bluesky posts

The records above are data: complete, addressable, and invisible unless
somebody goes looking. `post_bluesky` is the other half — the same milestones
as ordinary `app.bsky.feed.post` records.

What gets posted is deliberately narrow: a matter **arriving** (or being
held **materially incomplete**, and its assessment **recommencing** once the
parties supply what was missing), being **referred to phase 2**, being **decided**, its parties **applying for a public
benefit determination** and that being **decided**, having its assessment
**ceased**, going to the **Tribunal** or the **Federal Court**, the
**Tribunal deciding** (not a withdrawal, which decides nothing), or its parties
**offering a remedy** after filing (one filed with the notification is part of
its arrival; see [linkedin.md](linkedin.md) for what counts as one offer).

A Tribunal decision's headline says what now stands, from the appeal
summary's `outcome` and `effective_determination`
(`constants.tribunal.decision_kind`): "Competition Tribunal affirms ACCC
decision not to clear", "… sets aside ACCC decision and clears acquisition"
("… with conditions" when `effective_has_conditions`), "… varies ACCC
determination", and their mirror images for a reviewed clearance. It is read
off the merger-level summary, so two applicants heard together are one post,
made once every matter against the decision has concluded.
Questionnaires and timeline extensions are on the site and in the records;
posting them would turn a useful account into a firehose.

A **waiver** application is the exception to "arriving": the ACCC only
publishes a waiver once it has been determined, so its notification date is
never news — it would land seconds before the determination post, announcing
something already over. Waivers are posted on their determination only.

### Refiles

A notification that **re-files** an earlier matter — a waiver the ACCC refused,
an assessment that was suspended, or an application resubmitted, as recorded in
`data/processed/related_mergers.json` — arrives as **"Refiled with the ACCC"**
rather than "Notified to the ACCC", with a line naming the earlier matter
(`_REFILE_NOTES` in `post_bluesky.py`) and its own amber card, the colour of
the site's Refiled badge. It is still the matter's one `notified` milestone, so
a matter is never announced both ways.

The pair is only known once `detect_related_mergers` has run, after the
pipeline's commit, and then either auto-merged (an exact match) or left in a
review PR with an ntfy push. So the arrival of a matter in either state is
**held** (`scripts/atproto/refile_hold.py`):

- **Recorded but not yet regenerated** (an auto-merge, or a PR merged by hand):
  held until the pipeline run the merge starts has put `related_merger` in the
  detail file, then posted as a refile.
- **Suggested but not reviewed**: held for `REFILE_HOLD_SECONDS` (a repository
  variable, default 120) from when the suggestion was first seen
  (`data/processed/refile_holds.json`). The first step of
  `post-milestones.yml` sits that window out, watching `main` for the PR to be
  merged. Merge within it and the post waits for the regenerated data; close
  the PR, or leave it, and the arrival goes out as an ordinary notification
  when the window ends.

Only the arrival waits; any other milestone due on the same matter goes out as
usual.

Each post is a headline, the matter name, then the matter id, its stage and the
date, the link, and `#accc`:

```
Notification waiver granted: OceanaGold - Ausgold

WA-95041 · Waiver application · 17 Sep 2026

#accc
```

The tags come from `POST_HASHTAGS` and are published as
`app.bsky.richtext.facet#tag` facets, not just as
text — Bluesky indexes tags from the facet, so an unfaceted `#accc` would be
invisible to the search it was added for. Adding a tag to that tuple is all
there is to it, but each one costs characters the matter name would otherwise
have.

The link to the matter page is not in the text: it is the post's link card
(`app.bsky.embed.external`), which is what people tap anyway, and a URL in the
text only repeated it, truncated, in characters the matter name could have had.
The card has the matter's name as the title, the opening of its description
as the blurb (the register's Markdown flattened to plain text, then
`first_sentence()`: the first sentence, plus the second when the first is under
~100 characters, cut with "…" past 300 characters; a full stop after a name's
"Pty.", "Inc.", "S.A." or an initial does not end a sentence), and a thumbnail
drawn for that post by `scripts/atproto/card_image.py`: the milestone's
headline, the matter's name and id, on the colour the site gives that outcome
(green cleared, red refused, amber Phase 2 and refiles, indigo
Tribunal/Federal Court, purple ceased, the site green otherwise; a Tribunal
decision takes the colour of what now stands, indigo for a variation). Bluesky never unfurls a link by
itself — the card has to be in the record — and the image has to be uploaded
as a blob first. The image is drawn in memory and uploaded straight away; it
is never written to the repo or the Pages deployment, so it costs nothing
against the 20,000-file cap. The PDS keeps each blob for as long as its post
exists. If the card can't be drawn (no font on the runner) or its upload
fails, the post falls back to the site's own `frontend/public/og-image.png`,
uploaded once per run; if that fails too the posts still go out, with a
text-only card.

```bash
python -m scripts.atproto.post_bluesky --dry-run       # see what is due
python -m scripts.atproto.post_bluesky [--max-posts N]
```

Three safeguards, because this is the only part of the pipeline that speaks to
people rather than to files:

- Posting needs `ATPROTO_POST_ENABLED` **on top of** the credentials, so adding
  the step to a workflow is not the thing that starts posting.
- The first *enabled* run **seeds**: it records every milestone currently on
  the register as already seen and posts nothing. Switching posting on
  therefore cannot dump the back catalogue into a feed — whatever happens next
  is what gets posted.
- Before posting, the account's own last 100 posts are **read back**, and a
  milestone already among them (same card link, same headline) is recorded as
  posted rather than posted again. The state file only reaches `main` if the
  workflow's commit does, and a run that loses its commit to a rebase conflict
  has already posted — a fresh run posted WA-10035's waiver a second time
  before this check existed. A refile matches a post that announced it as
  plainly notified, too. A post already recorded against another milestone is
  never matched, since a matter's remedy offers share a link and a headline.
  If the posts can't be read back, the run posts nothing and the next one
  tries again.

`--max-posts` (default 10) caps a single run, so a re-scrape that rediscovers a
batch of matters cannot flood a feed; the overflow goes out next run, oldest
first.

Each kind of milestone is posted **once per matter**, whatever its date. The
state file keys posts as `MN-65005:determined:2026-09-22`, but the date is only
a record: the register re-dates things after the fact, and matching on it
announced MN-65005's refusal three times (under the referral date while the
Phase 2 date was still blank, then under each of two determination dates).

A determination is posted as soon as the register says the matter is decided,
even before it carries a determination date. The date then comes from the
determination document on the matter's timeline, and failing that the post goes
out undated (keyed `…:determined:undated`) rather than waiting a run for one.

---

## 4. Standard.site records

[Standard.site](https://standard.site) is the network's shared vocabulary for
things people read. Reading apps index it, and Bluesky shows a richer card for
a page that has a record. The site publishes one `site.standard.publication`
(mergers.fyi itself) and one `site.standard.document` per quarterly report.

**Off until the repo variable `ATPROTO_STANDARD_SITE_ENABLED` is `true`.** Then
the pipeline publishes, commits
`data/processed/atproto_standard_site.json`, and the next deploy adds the
verification below. Check what it would
write first:

```bash
python -m scripts.atproto.publish_standard_site --dry-run
```

### Verification

A reader trusts a record only if the site links back to it. `prerender.js`
writes both links from that file, so they only ever name records
that exist:

- `/.well-known/site.standard.publication`, whose body is the publication's
  AT-URI;
- `<link rel="site.standard.document">` in the raw HTML of any page whose path
  has a document (and `rel="site.standard.publication"` there and on the
  homepage).

Pages does not build for a commit that touches only `data/processed/` (see its
[watch list](deployment.md#dashboard-settings)). The pipeline commits this file
with the regenerated site data, which does build, so a new record's links go
live with that deploy or, at worst, the next one. Later rewrites don't need a
deploy: a record's URI never changes.

Losing the file is harmless: record keys are derived from each page's path and
first-published date, so the next run writes over the same records.

### What counts as a document

Something dated and written to be read, at an address that never shows anything
else. That leaves out matters (database rows, already
`fyi.mergers.matter`), the commentary (short notes sharing one page), and, for
now, the weekly digest: `/digest` shows a different digest every week.

**To add the digest later**, give each one a page of its own, prerendered like
`/quarterly/26Q3`, then add a function returning a `Document` per digest to
`SOURCES` in `scripts/atproto/standard_site.py`. Publishing, state,
verification tags and the pipeline step all work from the path and need no
change. The publication is the whole site rather than "Quarterly reports", so
digests join it as they are; a separate publication, for people to subscribe to
one series alone, would also still be possible.

---

## Configuration

### Tracked, public

`atproto/identity.json` — the DID, the handle and the PDS. All three are public
by design (the DID is served at `/.well-known/atproto-did` so the handle
resolves at all), so there is nothing to hide and a lot to gain from one
committed copy that the publishers, the build and this document all read.

### Secrets and variables

| Name | Where | Purpose |
| --- | --- | --- |
| `ATPROTO_APP_PASSWORD` | Repo secret | App password for the account. **Not** the account password — create one under Settings → Privacy and security → App passwords. |
| `ATPROTO_IDENTIFIER` | Repo variable (optional) | Login identifier. Defaults to the DID in `identity.json`, which is always correct; only needed to point a run at a different account. |
| `ATPROTO_POST_ENABLED` | Repo variable | `true` switches Bluesky posting on. |
| `ATPROTO_STANDARD_SITE_ENABLED` | Repo variable | `true` switches the `site.standard.*` records on. |
| `ATPROTO_DID` / `ATPROTO_SERVICE` | Env (optional) | Override the identity file — how the publishers get exercised against a throwaway account before the real one exists. |

An app password can write anything into the repo it opens, posts included, so
it is a repository secret like any other and never goes in a file.

Before publishing, `open_client` checks that the DID it logged in as matches
the one in `identity.json`. They differ when a password for the wrong account
gets set, and the failure that would cause — the whole register republished
into a stranger's repo — is not one worth discovering afterwards.

## Where it runs

The matters run in `pipeline.yml`, right after the static data is generated
and before the commit, so their state file lands in the same commit as the
data it describes. The posts run afterwards, in `post-milestones.yml` (on
`workflow_run` when the pipeline completes, beside LinkedIn; a pipeline run
that `GITHUB_TOKEN` started, such as the one after an auto-merge, gets no
`workflow_run`, so it dispatches the workflow itself), because a new
matter's arrival has to wait for the related-mergers review the pipeline opens
after its commit (see *Refiles* above); that workflow commits
`atproto_posts.json` with `[skip ci]`. Both skip in a fork or a PR run, where no
secret exists.

The lexicons have their own workflow, `publish-lexicons.yml`, triggered by a
push to `main` touching `atproto/lexicons/**` (or the workflow file) and by
`workflow_dispatch`, which takes a `dry_run` input. They are on a different
clock from the data: a schema moves only when a person edits one, so a
path-filtered push fires exactly then, where the pipeline would re-read both
records several times a day to learn that nothing had changed. It installs only
`requests`, since `publish_lexicons` reaches nothing else.

A missing `ATPROTO_APP_PASSWORD` behaves differently in the two cases, on
purpose. On a push it is a skip, like everywhere else in this repo — a fork has
no secrets and absent credentials never turn a run red. On a manual run it is an
error: somebody asked for the records to be written, and a green tick for
nothing happening is the wrong report.

## Trying it out without touching production

Every entry point has `--dry-run`, and none of them need credentials for it:

```bash
python -m scripts.atproto.publish_lexicons --dry-run
python -m scripts.atproto.publish_matters --dry-run
python -m scripts.atproto.post_bluesky --dry-run
python -m scripts.atproto.publish_standard_site --dry-run
```

To publish against a throwaway account, set `ATPROTO_DID` and
`ATPROTO_IDENTIFIER` to that account's, and point the state files elsewhere by
running in a scratch checkout.

## What is deliberately not here

- **A feed generator.** `app.bsky.feed.generator` needs a always-on service
  indexing the firehose, which is a Worker and a database, not a static site.
- **Standard.site documents for matters, commentary or the digest.** See
  [what counts as a document](#what-counts-as-a-document).
- **Backfilling posts.** See the seeding rule above.
