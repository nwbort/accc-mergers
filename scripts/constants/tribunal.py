"""Australian Competition Tribunal appeal constants.

When the ACCC clears or blocks a merger, the decision can be taken to the
Australian Competition Tribunal for limited merits review. Three routes exist:

  * a third party can seek review of a decision to clear a merger;
  * a party to the merger can seek review of a clearance granted only subject
    to conditions; and
  * a party can seek review of a refusal (at Phase 2 or at the public-benefits
    stage).

These ``appeal_type`` values are stored in ``data/processed/tribunal_appeals.json``
and surfaced on the frontend. The human-readable labels below must match the
``APPEAL_TYPE_LABELS`` map in
``frontend/src/constants/appeal.js``.
"""

from datetime import date, timedelta

# A party to the merger seeking review of a refusal (Phase 2 or public benefits).
PARTY_DENIAL = 'party_denial'
# A party seeking review of a clearance granted only subject to conditions.
PARTY_CONDITIONAL_CLEARANCE = 'party_conditional_clearance'
# A third party seeking review of a decision to clear.
THIRD_PARTY_CLEARANCE = 'third_party_clearance'

APPEAL_TYPES = frozenset({
    PARTY_DENIAL,
    PARTY_CONDITIONAL_CLEARANCE,
    THIRD_PARTY_CLEARANCE,
})

# appeal_type → short human label (kept in sync with the frontend).
APPEAL_TYPE_LABELS = {
    PARTY_DENIAL: 'Appeal against refusal',
    PARTY_CONDITIONAL_CLEARANCE: 'Appeal against conditional clearance',
    THIRD_PARTY_CLEARANCE: 'Third party appeal against clearance',
}

# Shown when an appeal record carries no ``appeal_type``, or one this code
# doesn't know. Hand-maintained records can arrive with the field missing, so
# every reader needs the same fallback rather than its own literal.
DEFAULT_APPEAL_TYPE_LABEL = 'Tribunal appeal'


def appeal_type_label(appeal: dict) -> str:
    """Human label for an appeal record's ``appeal_type``.

    Falls back to :data:`DEFAULT_APPEAL_TYPE_LABEL` for a missing or
    unrecognised type. Accepts a missing/empty record so callers can pass
    ``merger.get('appeal')`` straight in.
    """
    return APPEAL_TYPE_LABELS.get(
        (appeal or {}).get('appeal_type'), DEFAULT_APPEAL_TYPE_LABEL
    )


# Appeal lifecycle status. A matter is "current" while it is live before the
# tribunal and "concluded" once the tribunal has decided it, or it has been
# withdrawn/dismissed. Only a *current* appeal makes a merger "under appeal":
# a record (and its documents) can persist here long after the appeal itself
# has finished, so the presence of an appeal never implies a live one.
APPEAL_STATUS_CURRENT = 'current'
APPEAL_STATUS_CONCLUDED = 'concluded'

APPEAL_STATUSES = frozenset({
    APPEAL_STATUS_CURRENT,
    APPEAL_STATUS_CONCLUDED,
})

# Records without an explicit status are treated as current — a concluded
# appeal must be marked so deliberately (usually with an outcome).
DEFAULT_APPEAL_STATUS = APPEAL_STATUS_CURRENT


def is_current_appeal(appeal: dict) -> bool:
    """Return True when the appeal is still live before the tribunal.

    An appeal is current unless it is explicitly marked ``concluded``. Anything
    other than ``concluded`` (including a missing status) is treated as current
    so a freshly-scraped matter is never silently hidden.
    """
    if not appeal:
        return False
    return appeal.get('status', DEFAULT_APPEAL_STATUS) != APPEAL_STATUS_CONCLUDED


# The Tribunal's clock, all in calendar days (Competition and Consumer Act 2010).
# An application is made within 14 days of the ACCC's reasons going on the
# register (s 100C(1)(b)), and the applicant's concise statement within 30 days
# of applying (s 100D(3)(b)).
APPLICATION_DAYS = 14
CONCISE_STATEMENT_DAYS = 30
# The Tribunal decides within 90 days of the later of the two (s 100P(2)). It
# can add 60 days once (s 100P(3)) and 90 days once, for a complex matter or
# new evidence (s 100P(5)).
REVIEW_DAYS = 90
EXTENSION_DAYS = frozenset({60, 90, 150})


def _day(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or '')[:10])
    except ValueError:
        return None


def decision_due_date(appeal: dict, determination_date: str | None) -> str | None:
    """The last day the Tribunal has to decide ``appeal``, ``YYYY-MM-DD``.

    ``determination_date`` is when the determination under review, and so the
    ACCC's reasons, went on the register. Two things come from the hand-kept
    record: ``extension_days``, the total the Tribunal has granted itself in
    its directions (one of :data:`EXTENSION_DAYS`), and optionally
    ``concise_statement_date``, the day the applicant gave the Tribunal its
    concise statement. The latter is seldom public (the Tribunal lists the
    redacted version, days later), so without it the last day allowed is used,
    which makes the result the latest the deadline can be.

    ``None`` without the dates to work from, and for an application made before
    ``determination_date``: that is a review of an earlier (Phase 2)
    determination on a matter since decided on public benefit grounds, whose
    clock stopped for the public benefit application (s 100M(4)).
    """
    determined = _day(determination_date)
    filed = _day(appeal.get('filed_date'))
    if determined is None or filed is None or filed < determined:
        return None
    extension = appeal.get('extension_days') or 0
    if extension and extension not in EXTENSION_DAYS:
        raise ValueError(
            f"{appeal.get('tribunal_number')}: extension_days is {extension!r}; "
            f"s 100P allows {sorted(EXTENSION_DAYS)}"
        )
    statement = (
        _day(appeal.get('concise_statement_date'))
        or filed + timedelta(days=CONCISE_STATEMENT_DAYS)
    )
    clock_start = max(determined + timedelta(days=APPLICATION_DAYS), statement)
    return (clock_start + timedelta(days=REVIEW_DAYS + extension)).isoformat()


def appeal_records(entry) -> list[dict]:
    """The tribunal matters filed against one merger, as a list.

    A ``tribunal_appeals.json`` entry is a list with one record per tribunal
    matter, because one ACCC decision can be taken to the Tribunal more than
    once — both parties to MN-65005 lodged their own application (ACT 3 and
    ACT 4 of 2026). A bare record is accepted as a list of one, so a
    hand-edited entry in the old single-record shape still loads. Anything
    else (a missing entry, ``null``, an empty record) is no matter at all.
    The returned dicts are the entry's own objects, so a caller may update
    them in place.
    """
    if isinstance(entry, dict):
        return [entry] if entry else []
    if isinstance(entry, list):
        return [record for record in entry if isinstance(record, dict) and record]
    return []


# Tribunal outcome once an appeal is concluded — what the tribunal did with the
# ACCC decision under review.
OUTCOME_AFFIRMED = 'affirmed'      # ACCC decision upheld
OUTCOME_SET_ASIDE = 'set_aside'    # ACCC decision overturned
OUTCOME_VARIED = 'varied'          # ACCC decision varied (e.g. conditions changed)
OUTCOME_WITHDRAWN = 'withdrawn'    # appeal withdrawn before a decision
OUTCOME_DISMISSED = 'dismissed'    # appeal dismissed — ACCC decision stands

APPEAL_OUTCOMES = frozenset({
    OUTCOME_AFFIRMED,
    OUTCOME_SET_ASIDE,
    OUTCOME_VARIED,
    OUTCOME_WITHDRAWN,
    OUTCOME_DISMISSED,
})

# outcome → full human label, shown on the tribunal link card. Kept in sync
# with APPEAL_OUTCOME_LABELS in the frontend constants/appeal.js.
APPEAL_OUTCOME_LABELS = {
    OUTCOME_AFFIRMED: 'ACCC decision affirmed',
    OUTCOME_SET_ASIDE: 'ACCC decision set aside',
    OUTCOME_VARIED: 'ACCC decision varied',
    OUTCOME_WITHDRAWN: 'Appeal withdrawn',
    OUTCOME_DISMISSED: 'Appeal dismissed',
}

# What a concluded review did, as news: the outcome read against what now
# stands (``effective_determination``), since affirming a refusal and affirming
# a clearance are opposite stories. One classification shared by the Bluesky
# and LinkedIn milestone (post_bluesky.tribunal_decision_headline) and the
# digest email's lede and subject (send_weekly_email), so they cannot tell it
# differently. The Tribunal can affirm, vary or set aside; it cannot remit.
DECISION_AFFIRMS_REFUSAL = 'affirms_refusal'
DECISION_AFFIRMS_CLEARANCE = 'affirms_clearance'
DECISION_CLEARS = 'clears'
DECISION_CLEARS_WITH_CONDITIONS = 'clears_with_conditions'
DECISION_SETS_ASIDE_CLEARANCE = 'sets_aside_clearance'
DECISION_SETS_ASIDE = 'sets_aside'
DECISION_VARIES = 'varies'

_CLEARED = frozenset({'Approved', 'Not opposed'})
_BLOCKED = frozenset({'Not approved', 'Declined'})


def decision_kind(appeal: dict | None) -> str | None:
    """What a concluded review decided (``DECISION_*``), or ``None``.

    ``None`` while the review runs and for a withdrawn one, which decides
    nothing. A dismissal reads as an affirmation: either way the ACCC's
    determination stands. An affirmation with no ``effective_determination``
    is read as affirming a refusal, the only kind of review lodged so far.
    """
    appeal = appeal or {}
    if appeal.get('status') != APPEAL_STATUS_CONCLUDED:
        return None
    outcome = appeal.get('outcome')
    stands = appeal.get('effective_determination')
    if outcome in (OUTCOME_AFFIRMED, OUTCOME_DISMISSED):
        return DECISION_AFFIRMS_CLEARANCE if stands in _CLEARED else DECISION_AFFIRMS_REFUSAL
    if outcome == OUTCOME_SET_ASIDE:
        if stands in _CLEARED:
            return (
                DECISION_CLEARS_WITH_CONDITIONS
                if appeal.get('effective_has_conditions') else DECISION_CLEARS
            )
        return DECISION_SETS_ASIDE_CLEARANCE if stands in _BLOCKED else DECISION_SETS_ASIDE
    if outcome == OUTCOME_VARIED:
        return DECISION_VARIES
    return None


# The decision as a clause about a named matter, present tense (a subject line,
# a LinkedIn headline) and past (the email's lede). ``{name}`` is the matter.
DECISION_PHRASES = {
    DECISION_AFFIRMS_REFUSAL: (
        'Competition Tribunal affirms ACCC decision not to clear {name}',
        "the Competition Tribunal affirmed the ACCC's decision not to clear {name}",
    ),
    DECISION_AFFIRMS_CLEARANCE: (
        'Competition Tribunal affirms ACCC decision to clear {name}',
        "the Competition Tribunal affirmed the ACCC's decision to clear {name}",
    ),
    DECISION_CLEARS: (
        'Competition Tribunal sets aside ACCC decision and clears {name}',
        "the Competition Tribunal set aside the ACCC's decision and cleared {name}",
    ),
    DECISION_CLEARS_WITH_CONDITIONS: (
        'Competition Tribunal sets aside ACCC decision and clears {name} with conditions',
        "the Competition Tribunal set aside the ACCC's decision and cleared {name} with conditions",
    ),
    DECISION_SETS_ASIDE_CLEARANCE: (
        'Competition Tribunal sets aside ACCC decision to clear {name}',
        "the Competition Tribunal set aside the ACCC's decision to clear {name}",
    ),
    DECISION_SETS_ASIDE: (
        'Competition Tribunal sets aside ACCC decision on {name}',
        "the Competition Tribunal set aside the ACCC's decision on {name}",
    ),
    DECISION_VARIES: (
        'Competition Tribunal varies ACCC determination on {name}',
        "the Competition Tribunal varied the ACCC's determination on {name}",
    ),
}


def decision_phrase(appeal: dict | None, name: str, *, past: bool = False) -> str | None:
    """The decision on ``name`` as a clause, or ``None`` if there is none."""
    kind = decision_kind(appeal)
    if kind is None:
        return None
    return DECISION_PHRASES[kind][1 if past else 0].format(name=name)


# outcome → short suffix appended to the effective determination on the status
# badge, mirroring the "· with conditions" treatment (e.g. "Approved · on
# appeal", "Not approved · confirmed on appeal"). Kept in sync with the
# frontend's APPEAL_OUTCOME_BADGE_SUFFIX.
APPEAL_OUTCOME_BADGE_SUFFIXES = {
    OUTCOME_AFFIRMED: 'confirmed on appeal',
    OUTCOME_DISMISSED: 'confirmed on appeal',
    OUTCOME_WITHDRAWN: 'appeal withdrawn',
    OUTCOME_SET_ASIDE: 'on appeal',
    OUTCOME_VARIED: 'varied on appeal',
}
