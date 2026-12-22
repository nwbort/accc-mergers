"""Link each merger to the other matters between the same parties.

Some matters come back to the ACCC between the same buyer and the same target
without being a refile: a venture fund's successive rounds in one company
(Blackbird Ventures' Series E, F and G in Baseten Labs, each its own waiver),
a buyer taking several assets from one seller in separate filings (Gold Fields'
two Kambalda acquisitions from BHP), or an interest moved between one investor's
fund vehicles. ``related_mergers.json`` is for refiles only, and those pairs
drive the refiled badge, page and milestone posts, so these get a field of
their own, ``same_party_mergers``.

Two matters are linked when either

* they share an acquirer party page *and* a target party page (the
  ``party_page`` ids :func:`outputs.parties.build_party_pages` attaches, so a
  ``related_parties.json`` group counts as one party). A party named on both
  sides of a matter doesn't count as its target: that is a register data slip
  (an acquirer listed as its own target), not a second deal between two
  parties. Or
* their merger names are the same once normalised. This catches matters whose
  parties are recorded under different fund-vehicle names that no group joins
  yet (Airtree – HotDoc).

Sharing only an acquirer or only a seller is not enough: that is what the
party pages are for. A matter's refile partner (``related_merger``) is never
listed, since it already has its own link. ``same_party_mergers.json`` adds or
removes pairs by hand and labels matters ("Series F").

Links are pairwise, not transitive: a matter lists exactly the matters it pairs
with, never a matter reached only through a third.
"""

from __future__ import annotations

import json
from itertools import combinations
from pathlib import Path

from scripts.detect.party_matching import normalise_name
from scripts.paths import REPO_ROOT

SAME_PARTY_MERGERS_JSON = REPO_ROOT / "data" / "processed" / "same_party_mergers.json"

FIELD = 'same_party_mergers'


def load_overrides(path: Path = SAME_PARTY_MERGERS_JSON) -> dict:
    """Read the hand overrides as ``{'added', 'excluded', 'labels'}``.

    A missing or malformed file reads as no overrides, so the computed links
    still go out.
    """
    empty = {'added': set(), 'excluded': set(), 'labels': {}}
    if not Path(path).exists():
        return empty
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        print(f"Warning: Could not load {Path(path).name}: {e}")
        return empty

    def _pairs(entries) -> set[frozenset]:
        return {
            frozenset((e['from'], e['to']))
            for e in entries or []
            if isinstance(e, dict) and e.get('from') and e.get('to') and e['from'] != e['to']
        }

    labels = {
        mid: label.strip()
        for mid, label in (data.get('labels') or {}).items()
        if isinstance(label, str) and label.strip()
    }
    return {
        'added': _pairs(data.get('added')),
        'excluded': _pairs(data.get('excluded')),
        'labels': labels,
    }


def _page_ids(merger: dict, field: str) -> set[str]:
    return {
        p['party_page']['id']
        for p in merger.get(field) or []
        if isinstance(p, dict) and (p.get('party_page') or {}).get('id')
    }


def _same_parties(a: dict, b: dict) -> bool:
    """Do two matters share an acquirer and a target party page?"""
    acq_a, acq_b = _page_ids(a, 'acquirers'), _page_ids(b, 'acquirers')
    if not acq_a & acq_b:
        return False
    targets = (_page_ids(a, 'targets') & _page_ids(b, 'targets')) - acq_a - acq_b
    return bool(targets)


def _name_key(merger: dict) -> str:
    return normalise_name(merger.get('merger_name') or '')


def find_pairs(mergers: list, overrides: dict | None = None) -> set[frozenset]:
    """Every linked pair of merger ids, overrides applied."""
    overrides = overrides or {'added': set(), 'excluded': set()}
    by_id = {m['merger_id']: m for m in mergers if m.get('merger_id')}

    # Index by normalised merger name and by (acquirer, target) party_page pairs
    # so we only pair mergers that actually share a key instead of scanning all
    # O(N^2) combinations. Subtracting each merger's own acquirers from its
    # targets is equivalent to `(tgt_a & tgt_b) - acq_a - acq_b` because
    # `(A & B) - C - D == (A - C) & (B - D)`.
    by_name: dict[str, list[str]] = {}
    by_party_pair: dict[tuple[str, str], list[str]] = {}
    for mid, m in by_id.items():
        name = _name_key(m)
        if name:
            by_name.setdefault(name, []).append(mid)
        acquirers = _page_ids(m, 'acquirers')
        if acquirers:
            targets = _page_ids(m, 'targets') - acquirers
            for acq in acquirers:
                for tgt in targets:
                    by_party_pair.setdefault((acq, tgt), []).append(mid)

    pairs: set[frozenset] = set()
    for group in by_name.values():
        if len(group) > 1:
            for a, b in combinations(group, 2):
                pairs.add(frozenset((a, b)))
    for group in by_party_pair.values():
        if len(group) > 1:
            for a, b in combinations(group, 2):
                pairs.add(frozenset((a, b)))

    pairs |= {p for p in overrides['added'] if p <= by_id.keys()}
    pairs -= overrides['excluded']

    # The refile partner already has its own link.
    for m in by_id.values():
        partner = (m.get('related_merger') or {}).get('merger_id')
        if partner:
            pairs.discard(frozenset((m['merger_id'], partner)))
    return pairs


def _card(merger: dict, label: str | None) -> dict:
    """What a listing of the matter needs: its link, when it was filed, its outcome."""
    card = {
        'merger_id': merger['merger_id'],
        'merger_name': merger.get('merger_name'),
        'is_waiver': bool(merger.get('is_waiver')),
    }
    if merger.get('effective_notification_datetime'):
        card['effective_notification_datetime'] = merger['effective_notification_datetime']
    # One outcome label, as the similar-merger cards carry.
    if merger.get('accc_determination'):
        card['accc_determination'] = merger['accc_determination']
    elif merger.get('status'):
        card['status'] = merger['status']
    if label:
        card['label'] = label
    return card


def _filed_order(card: dict) -> tuple:
    return (card.get('effective_notification_datetime') or '9999', card['merger_id'])


def link_same_party_mergers(mergers: list, overrides: dict | None = None) -> int:
    """Attach ``same_party_mergers`` to each merger in place, oldest filing first.

    Needs ``party_page`` on the parties (run after ``build_party_pages``) and
    ``related_merger`` (after ``link_related_mergers``). A merger with no such
    matters gets no field. Returns the number of mergers linked.
    """
    overrides = overrides or load_overrides()
    labels = overrides.get('labels', {})
    by_id = {m['merger_id']: m for m in mergers if m.get('merger_id')}

    partners: dict[str, set[str]] = {}
    for pair in find_pairs(mergers, overrides):
        a, b = sorted(pair)
        partners.setdefault(a, set()).add(b)
        partners.setdefault(b, set()).add(a)

    for m in by_id.values():
        m.pop(FIELD, None)
        others = partners.get(m['merger_id'])
        if others:
            m[FIELD] = sorted(
                (_card(by_id[o], labels.get(o)) for o in others), key=_filed_order,
            )
    return len(partners)
