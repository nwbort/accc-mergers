"""Tests for the weekly digest email.

Focused on how a conditional clearance is presented. The ACCC register
publishes one as a plain "Approved" and carries the conditions separately in
``has_conditions``, so without explicit handling a conditional clearance reads
as an unconditional one in both the lede and the tables.
"""

import json
import re
import sys
import time
import unittest.mock

import pytest

# Mock heavy transitive imports before importing modules that need them
sys.modules.setdefault('pdfplumber', unittest.mock.MagicMock())
sys.modules.setdefault('markdownify', unittest.mock.MagicMock())
sys.modules.setdefault('requests', unittest.mock.MagicMock())

from scripts import send_weekly_email as swe
from scripts.constants import merger_status


def _cleared(merger_id, name, has_conditions=False, **overrides):
    merger = {
        'merger_id': merger_id,
        'merger_name': name,
        'accc_determination': 'Approved',
        'phase_1_determination': 'Approved',
        'determination_publication_date': '2026-03-04T00:00:00Z',
        'has_conditions': has_conditions,
    }
    merger.update(overrides)
    return merger


def _digest(cleared=None, new_deals=None):
    return {
        'period_start': '2026-03-02T00:00:00+11:00',
        'period_end': '2026-03-08T23:59:59+11:00',
        'new_deals_notified': new_deals or [],
        'deals_cleared': cleared or [],
        'deals_referred_to_phase_2': [],
        'deals_declined': [],
        'deals_assessment_ceased': [],
        'deals_appealed_to_tribunal': [],
        'ongoing_phase_1': [],
        'ongoing_phase_2': [],
        'ongoing_tribunal_appeals': [],
    }


def _text(html):
    return re.sub(r'<[^>]+>', '', html)


def _modern_view(html):
    """The email as every client but classic Outlook reads it: the mso-only
    conditional comments are just comments."""
    return re.sub(r'<!--\[if mso\]>.*?<!\[endif\]-->', '', html, flags=re.DOTALL)


def _outlook_view(html):
    """The email as classic Outlook reads it: mso-only content shown, the
    not-mso blocks dropped."""
    html = re.sub(r'<!--\[if !mso\]><!-->.*?<!--<!\[endif\]-->', '', html, flags=re.DOTALL)
    return re.sub(r'<!--\[if mso\]>(.*?)<!\[endif\]-->', r'\1', html, flags=re.DOTALL)


def _nested_links(html):
    """True when an <a> opens inside another, which no client renders."""
    depth = 0
    for tag in re.findall(r'<(/?)a[ >]', html):
        depth += -1 if tag else 1
        if depth > 1:
            return True
    return False


class TestConditionsNote:
    def test_no_note_when_nothing_was_conditional(self):
        assert swe.conditions_note(0) == ''

    def test_note_reads_as_a_bracketed_rider(self):
        assert swe.conditions_note(2) == ' (2 with conditions)'


class TestWithConditions:
    def test_true_when_flagged(self):
        assert swe.with_conditions(_cleared('MN-1', 'A', has_conditions=True)) is True

    def test_false_when_not_flagged(self):
        assert swe.with_conditions(_cleared('MN-1', 'A')) is False

    def test_false_for_an_archived_digest_that_predates_the_field(self):
        merger = _cleared('MN-1', 'A')
        del merger['has_conditions']
        assert swe.with_conditions(merger) is False


class TestLede:
    def _lede(self, digest):
        return _text(swe.build_lede(swe._counts(digest)))

    def test_conditional_clearances_are_bracketed_after_the_count(self):
        digest = _digest(
            cleared=[
                _cleared('MN-1', 'One', has_conditions=True),
                _cleared('MN-2', 'Two', has_conditions=True),
                _cleared('MN-3', 'Three'),
            ],
            new_deals=[{'merger_id': 'MN-9', 'merger_name': 'Nine'}],
        )
        assert 'cleared 3 (2 with conditions).' in self._lede(digest)

    def test_no_bracket_when_every_clearance_was_unconditional(self):
        digest = _digest(
            cleared=[_cleared('MN-1', 'One')],
            new_deals=[{'merger_id': 'MN-9', 'merger_name': 'Nine'}],
        )
        lede = self._lede(digest)
        assert 'cleared 1.' in lede
        assert 'with conditions' not in lede

    def test_bracket_also_appears_in_the_no_new_deals_sentence(self):
        digest = _digest(cleared=[_cleared('MN-1', 'One', has_conditions=True)])
        assert 'cleared 1 deal (1 with conditions) this week' in self._lede(digest)


class TestLedeOnFoot:
    def _lede(self, p1=0, p2=0, pb=0):
        digest = _digest()
        digest['ongoing_phase_1'] = [{'merger_id': f'P1-{i}'} for i in range(p1)]
        digest['ongoing_phase_2'] = [{'merger_id': f'P2-{i}'} for i in range(p2)]
        digest['ongoing_public_benefit'] = [{'merger_id': f'PB-{i}'} for i in range(pb)]
        return _text(swe.build_lede(swe._counts(digest)))

    def test_public_benefit_matters_count_as_on_foot(self):
        assert ('38 assessments remain on foot – 35 in phase 1, 2 in phase 2 '
                'and 1 in the public benefit phase.') in self._lede(35, 2, 1)

    def test_two_phases_without_public_benefit_read_as_before(self):
        assert '37 assessments remain on foot – 35 in phase 1 and 2 in phase 2.' in self._lede(35, 2)

    def test_a_lone_public_benefit_matter(self):
        assert '1 assessment remains on foot, all in the public benefit phase.' in self._lede(pb=1)

    def test_digest_that_predates_the_public_benefit_list(self):
        digest = _digest()
        digest['ongoing_phase_1'] = [{'merger_id': 'P1'}]
        assert 'all in phase 1' in _text(swe.build_lede(swe._counts(digest)))


class TestLedeToPublicBenefit:
    def test_a_move_to_the_public_benefit_phase_is_reported(self):
        digest = _digest()
        digest['deals_to_public_benefit'] = [{'merger_id': 'MN-1', 'merger_name': 'One'}]
        lede = _text(swe.build_lede(swe._counts(digest)))
        assert 'One deal moved to the public benefit phase.' in lede

    def test_it_joins_the_other_outcomes_in_one_sentence(self):
        digest = _digest()
        digest['deals_referred_to_phase_2'] = [{'merger_id': 'MN-1'}]
        digest['deals_to_public_benefit'] = [{'merger_id': 'MN-2'}, {'merger_id': 'MN-3'}]
        lede = _text(swe.build_lede(swe._counts(digest)))
        assert ('One deal was referred to a phase 2 review and two deals moved '
                'to the public benefit phase.') in lede

    def test_nothing_is_said_in_a_week_without_one(self):
        assert 'public benefit' not in _text(swe.build_lede(swe._counts(_digest())))

    def test_the_text_email_counts_it(self):
        digest = _digest()
        digest['deals_to_public_benefit'] = [{'merger_id': 'MN-1', 'merger_name': 'One'}]
        assert 'To public benefit    : 1' in swe.build_text_email(digest)


class TestDecisionRows:
    def test_a_conditional_clearance_is_chipped_in_the_html(self):
        digest = _digest(cleared=[_cleared('MN-1', 'One', has_conditions=True)])
        assert 'With conditions' in swe.build_decisions(digest)

    def test_an_unconditional_clearance_is_not(self):
        digest = _digest(cleared=[_cleared('MN-1', 'One')])
        html = swe.build_decisions(digest)
        assert 'Cleared' in html
        assert 'With conditions' not in html


class TestDecisionOrder:
    """Tribunal, then public benefit, phase 2, phase 1, waiver; within each
    group declines and referrals to phase 2, then public benefit applications
    and ceased assessments, then clearances."""

    def _order(self, **buckets):
        digest = _digest()
        digest.update(buckets)
        return [e["merger"]["merger_id"] for e in swe._decision_entries(digest)]

    def test_groups_run_tribunal_to_waiver_with_adverse_outcomes_first(self):
        order = self._order(
            deals_cleared=[
                _cleared('W-OK', 'Waiver ok', is_waiver=True, phase_1_determination=None),
                _cleared('P1-OK', 'Phase 1 ok'),
                _cleared('P2-OK', 'Phase 2 ok', phase_1_determination='Referred to phase 2',
                         phase_2_determination='Approved'),
                _cleared('PB-OK', 'PB ok', phase_1_determination='Referred to phase 2',
                         phase_2_determination='Not approved',
                         public_benefits_determination='Approved'),
            ],
            deals_declined=[
                _cleared('W-NO', 'Waiver no', is_waiver=True, accc_determination='Declined',
                         phase_1_determination=None),
                _cleared('P2-NO', 'Phase 2 no', accc_determination='Not approved',
                         phase_1_determination='Referred to phase 2',
                         phase_2_determination='Not approved'),
            ],
            deals_referred_to_phase_2=[{
                'merger_id': 'P1-REF', 'merger_name': 'Referred',
                'phase_1_determination': 'Referred to phase 2',
            }],
            deals_decided_by_tribunal=[
                {'merger_id': 'T-OK', 'merger_name': 'Tribunal ok',
                 'appeal': {'outcome': 'set_aside', 'effective_determination': 'Approved'}},
                {'merger_id': 'T-NO', 'merger_name': 'Tribunal no',
                 'appeal': {'outcome': 'affirmed', 'effective_determination': 'Not approved'}},
            ],
        )
        assert order == [
            'T-NO', 'T-OK', 'PB-OK', 'P2-NO', 'P2-OK', 'P1-REF', 'P1-OK', 'W-NO', 'W-OK',
        ]

    def test_ceased_assessment_sits_between_declines_and_clearances(self):
        order = self._order(
            deals_cleared=[_cleared('P2-OK', 'Phase 2 ok', phase_2_determination='Approved')],
            deals_declined=[_cleared('P2-NO', 'Phase 2 no', accc_determination='Not approved',
                                     phase_2_determination='Not approved')],
            deals_assessment_ceased=[{
                'merger_id': 'P2-CEASED', 'merger_name': 'Ceased',
                'stage': 'Phase 2 - detailed assessment',
            }],
        )
        assert order == ['P2-NO', 'P2-CEASED', 'P2-OK']

    def test_a_stage_read_off_the_register_is_escaped(self):
        digest = _digest()
        digest['deals_assessment_ceased'] = [{
            'merger_id': 'P1-CEASED', 'merger_name': 'Ceased', 'stage': 'Phase 1 <b> review & more',
        }]
        assert 'Phase 1 &lt;b&gt; review &amp; more' in swe.build_decisions(digest)

    def test_public_benefit_application_sits_between_that_phases_outcomes(self):
        order = self._order(
            deals_cleared=[_cleared('PB-OK', 'PB ok', public_benefits_determination='Approved')],
            deals_declined=[
                _cleared('PB-NO', 'PB no', public_benefits_determination='Not approved'),
                _cleared('P2-NO', 'Phase 2 no', phase_2_determination='Not approved'),
            ],
            deals_to_public_benefit=[{'merger_id': 'PB-NEW', 'merger_name': 'Applied'}],
        )
        assert order == ['PB-NO', 'PB-NEW', 'PB-OK', 'P2-NO']

    def test_tribunal_row_states_the_outcome(self):
        digest = _digest()
        digest['deals_decided_by_tribunal'] = [{
            'merger_id': 'T-1', 'merger_name': 'Tribunal one',
            'appeal': {'outcome': 'affirmed', 'effective_determination': 'Not approved',
                       'concluded_date': '2026-03-05'},
        }]
        html = _text(swe.build_decisions(digest))
        assert 'Declined' in html
        assert 'ACCC decision affirmed' in html


class TestTextEmail:
    def test_summary_count_and_table_row_both_say_with_conditions(self):
        digest = _digest(cleared=[
            _cleared('MN-1', 'One', has_conditions=True),
            _cleared('MN-2', 'Two'),
        ])
        text = swe.build_text_email(digest)

        assert 'Cleared              : 2 (1 with conditions)' in text
        assert 'One (with conditions)' in text
        assert 'Two (with conditions)' not in text

    def test_unconditional_week_is_left_alone(self):
        digest = _digest(cleared=[_cleared('MN-1', 'One')])
        text = swe.build_text_email(digest)

        assert 'Cleared              : 1\n' in text
        assert 'with conditions' not in text


class TestHeaderBanner:
    # 2026-03-02 is not a feedback week; 2026-02-23 is (weeks since 2024-01-01 % 8 == 0).
    def test_ordinary_week_links_to_linkedin_and_bluesky(self):
        html = swe.build_html_email(_digest())
        assert f'href="{swe.LINKEDIN_URL}"' in html
        assert f'href="{swe.BLUESKY_URL}"' in html
        text = swe.build_text_email(_digest())
        assert swe.LINKEDIN_URL in text and swe.BLUESKY_URL in text

    def test_feedback_week_keeps_the_feedback_ask_instead(self):
        digest = _digest()
        digest['period_start'] = '2026-02-23T00:00:00+11:00'
        assert swe._is_feedback_week(digest['period_start'])
        html = swe.build_html_email(digest)
        assert 'market gossip' in html
        assert swe.LINKEDIN_URL not in html

    def test_signup_banner_restores_the_forwarded_prompt(self):
        html = swe.build_html_email(_digest(), banner='signup')
        assert 'Were you forwarded this email?' in html
        assert swe.LINKEDIN_URL not in html
        text = swe.build_text_email(_digest(), banner='signup')
        assert swe.LINKEDIN_URL not in text
        assert 'Follow mergers.fyi' not in text

    def test_banner_env_var_selects_the_banner(self, monkeypatch):
        monkeypatch.setenv('BANNER', 'signup')
        assert 'Were you forwarded' in swe.build_html_email(_digest())
        monkeypatch.delenv('BANNER')
        assert swe.LINKEDIN_URL in swe.build_html_email(_digest())


class TestNoBanner:
    """BANNER=none: no strip under the masthead, not even a feedback week's."""

    FEEDBACK_WEEK = '2026-11-30T00:00:00+11:00'

    def _feedback_digest(self):
        digest = _digest()
        digest['period_start'] = self.FEEDBACK_WEEK
        return digest

    def test_it_is_a_feedback_week(self):
        assert swe._is_feedback_week(self.FEEDBACK_WEEK)
        assert 'Got thoughts' in swe.build_html_email(self._feedback_digest(), 'social')

    def test_none_leaves_the_strip_out_even_in_a_feedback_week(self):
        html = swe.build_html_email(self._feedback_digest(), 'none')
        assert '<!-- BANNER -->' not in html
        assert 'Got thoughts' not in html
        assert 'now on social media' not in html
        assert 'Were you forwarded' not in html
        text = swe.build_text_email(self._feedback_digest(), 'none')
        assert 'Got thoughts' not in text
        assert 'Follow mergers.fyi' not in text
        assert 'Unsubscribe' in text

    def test_none_is_an_accepted_choice(self):
        assert 'none' in swe.BANNERS


class TestPromo:
    PROMO = {
        'path': '/somewhere',
        'title': 'Something new & shiny',
        'description': 'A description of it.',
        'cta': 'Go see',
    }

    def test_promo_card_links_its_page_in_both_versions(self):
        html = swe.build_html_email(_digest(), promo=self.PROMO)
        href = f'href="{swe.SITE_BASE}/somewhere"'
        # One link around the whole card; classic Outlook links the title and
        # the call to action instead.
        assert _modern_view(html).count(href) == 1
        # Title, description and call to action.
        assert _outlook_view(html).count(href) == 3
        assert 'Something new &amp; shiny' in html
        assert 'Go see' in html
        text = swe.build_text_email(_digest(), promo=self.PROMO)
        assert 'Something new & shiny' in text
        assert f'{swe.SITE_BASE}/somewhere' in text

    def test_no_promo_renders_no_card(self):
        html = swe.build_html_email(_digest(), promo=None)
        assert '<!-- PROMO -->' in html  # the slot, empty
        assert swe.build_promo(None) == ''
        assert 'Something new' not in swe.build_text_email(_digest(), promo=None)

    def test_promo_sits_alongside_the_header_banner(self):
        html = swe.build_html_email(_digest(), promo=self.PROMO)
        assert f'href="{swe.LINKEDIN_URL}"' in html

    def test_promo_can_link_off_site(self):
        promo = {'href': 'https://example.com/live?a=1&b=2', 'title': 'Live now'}
        html = swe.build_html_email(_digest(), promo=promo)
        assert 'href="https://example.com/live?a=1&amp;b=2"' in html
        assert swe.SITE_BASE + 'https://' not in html
        text = swe.build_text_email(_digest(), promo=promo)
        assert 'https://example.com/live?a=1&b=2' in text

    ART_PROMO = {
        'path': '/merged',
        'eyebrow': '2026 year in review',
        'title': 'Australia Merged',
        'description': 'How well do you know it?',
        'cta': 'Play',
        'art': {'path': '/email/art.png', 'width': 190, 'height': 230},
    }

    def test_a_promo_with_art_is_the_tall_card(self):
        html = swe.build_promo(self.ART_PROMO)
        # The picture, absolute (an email has no site to be relative to) and
        # sized, so Outlook lays it out before it loads.
        assert f'src="{swe.SITE_BASE}/email/art.png"' in html
        assert 'width="190" height="230"' in html
        # Words, button and picture, each its own link: classic Outlook drops
        # one link wrapped round a table.
        href = f'href="{swe.SITE_BASE}/merged"'
        assert html.count(href) == 5
        for text in ('2026 year in review', 'Australia Merged', 'How well do you know it?', 'Play'):
            assert text in html
        # The button is a filled cell, so Outlook draws it.
        assert 'bgcolor="#ffffff"' in html

    def test_the_art_can_load_from_a_branch_preview(self, monkeypatch):
        """ASSET_BASE moves the pictures (a test send from a branch); the
        links stay on the live site."""
        preview = 'https://some-branch.mergers-fyi.pages.dev'
        monkeypatch.setattr(swe, 'ASSET_BASE', preview)
        html = swe.build_promo(self.ART_PROMO)
        assert f'src="{preview}/email/art.png"' in html
        assert f'href="{swe.SITE_BASE}/merged"' in html
        assert f'href="{preview}' not in html

    def test_the_art_column_goes_on_a_phone(self):
        html = swe.build_html_email(_digest(), promo=self.ART_PROMO)
        assert 'class="promo-art"' in html
        assert '.promo-art {display:none !important;' in html

    def test_the_text_version_keeps_the_eyebrow(self):
        text = swe.build_text_email(_digest(), promo=self.ART_PROMO)
        assert 'Australia Merged: 2026 year in review' in text

    def test_the_default_promos_art_is_on_the_site(self):
        art = (swe.PROMO or {}).get('art')
        if not art or art.get('src'):
            return
        public = swe.Path(__file__).resolve().parents[2] / 'frontend/public'
        assert (public / art['path'].lstrip('/')).is_file(), art['path']

    def test_default_promo_points_at_a_real_quarter(self):
        promo = swe.PROMO
        if promo is None:
            return
        if 'href' in promo:
            assert promo['href'].startswith('https://')
            return
        if 'path' not in promo:
            return  # a teaser, linking nowhere
        assert promo['path'].startswith('/')
        if promo['path'].startswith('/quarterly/'):
            data = json.loads((swe.Path(__file__).resolve().parents[2] / 'frontend/public/data/quarterly.json').read_text())
            keys = {q['url_key'] for q in data['quarters']}
            assert promo['path'].removeprefix('/quarterly/') in keys


    def test_teaser_promo_has_no_link_or_call_to_action(self):
        promo = {'title': 'Coming soon', 'description': 'Something on its way.'}
        html = swe.build_promo(promo)
        assert 'Coming soon' in html and 'Something on its way.' in html
        assert 'href=' not in html
        assert 'Read more' not in html
        text = swe.build_text_email(_digest(), promo=promo)
        assert 'Coming soon\nSomething on its way.\n\n' in text


class TestWholeCardLinks:
    """Every card links as a whole where the client allows it, and classic
    Outlook, which can't link a block, keeps a link on the title."""

    def _html(self):
        digest = _digest(
            cleared=[_cleared('MN-1', 'Cleared Co')],
            new_deals=[{'merger_id': 'MN-2', 'merger_name': 'New Co',
                        'effective_notification_datetime': '2026-03-03T00:00:00Z'}],
        )
        digest['ongoing_phase_1'] = [{'merger_id': 'MN-3', 'merger_name': 'Pending Co',
                                      'end_of_determination_period': '2026-04-01T00:00:00Z'}]
        return swe.build_html_email(digest)

    def test_each_matter_is_one_block_link(self):
        modern = _modern_view(self._html())
        for mid in ('MN-1', 'MN-2', 'MN-3'):
            links = re.findall(rf'<a href="{swe.SITE_BASE}/mergers/{mid}"([^>]*)>', modern)
            assert len(links) == 1
            assert 'display:block' in links[0]

    def test_outlook_links_every_line_of_a_card(self):
        outlook = _outlook_view(self._html())
        assert 'display:block' not in ''.join(
            re.findall(rf'<a href="{swe.SITE_BASE}/mergers/[^"]*"[^>]*>', outlook)
        )
        sections = outlook.split('<!-- SECTIONS -->')[1].split('<!-- FOOTER -->')[0]
        unlinked = _text(re.sub(r'<a [^>]*>.*?</a>', '', sections, flags=re.DOTALL))
        # Section heads, group labels and column heads are all that is left.
        for card_text in ('New Co', 'MN-2', 'Notified', 'Cleared Co', 'Cleared',
                          'Phase 1 &middot;', 'Pending Co', '1 Apr 2026'):
            assert card_text in _text(sections)
            assert card_text not in unlinked

    def test_no_link_nests_inside_another(self):
        html = self._html()
        assert not _nested_links(_modern_view(html))
        assert not _nested_links(_outlook_view(html))

    def test_scoreboard_tiles_are_padded_block_links(self):
        tiles = re.findall(rf'<a href="{swe.SITE_BASE}/digest#[^"]*" class="tile" style="([^"]*)"', self._html())
        assert tiles
        assert all('display:block' in t and 'padding:' in t for t in tiles)


class TestMastheadAndFooter:
    def test_wordmark_links_home_and_date_links_the_digest(self):
        html = swe.build_html_email(_digest())
        masthead = html.split('<!-- MASTHEAD -->')[1].split('<!-- HEADLINE')[0]
        assert f'<a href="{swe.SITE_BASE}" style="text-decoration:none;"><span' in masthead
        # The date and "View online" are one link.
        digest_link = re.search(rf'<a href="{swe.SITE_BASE}/digest"[^>]*>(.*?)</a>', masthead).group(1)
        assert '2–8 March 2026' in digest_link
        assert 'View online' in digest_link

    def test_footer_signoff_wears_the_wordmark_dot(self):
        html = swe.build_html_email(_digest())
        assert f'mergers<span style="color:{swe.FOOTER_DOT};">.</span>fyi</a>.' in html


# ---------------------------------------------------------------------------
# Cutting the snippet at the "(the Acquisition)" defined term
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("Acme proposes to acquire Target Pty Ltd (the **Acquisition**).",
     "Acme proposes to acquire Target Pty Ltd."),
    ("Acme acquires Target (**the Acquisition**).", "Acme acquires Target."),
    ("Acme acquires Target (the\xa0**Proposed Acquisition**).", "Acme acquires Target."),
    ("Acme acquires Target and Other (together, the Acquisition).",
     "Acme acquires Target and Other."),
    ("Acme acquires Target (Acquisition)", "Acme acquires Target."),
    # Whatever follows the defining sentence is detail.
    ("Acme acquires Target (the Acquisition). The Acquisition comprises a mill.",
     "Acme acquires Target."),
    ("Acme acquires Target (Target), (the Acquisition) by way of merger.",
     "Acme acquires Target (Target)."),
])
def test_truncate_cuts_at_acquisition_term(raw, expected):
    assert swe.truncate(raw) == expected


@pytest.mark.parametrize("raw", [
    # A party's short name still carries information.
    "Acme acquires Target Holdings (KKR).",
    # "acquisition" inside a substantive bracket is not the defined term.
    "Acme acquires Target (other than vehicles set up for the proposed acquisition).",
])
def test_truncate_keeps_other_parentheticals(raw):
    assert swe.truncate(raw) == raw


def test_truncate_still_caps_a_long_defining_sentence():
    raw = "Acme acquires " + "word " * 60 + "(the Acquisition). More."
    out = swe.truncate(raw)
    assert out.endswith("…") and len(out) <= 201



class TestNote:
    NOTE = {
        "period_start": "2026-12-14",
        "title": "See you in the new year",
        "description": "Thanks & goodbye.",
    }

    def _week(self, monday):
        return {**_digest(), "period_start": f"{monday}T00:00:00+11:00"}

    def test_the_note_replaces_the_social_strip_in_its_own_week(self):
        digest = self._week("2026-12-14")
        html = swe.build_html_email(digest, banner="social", note=self.NOTE)
        assert "See you in the new year" in html
        assert "Thanks &amp; goodbye." in html
        assert swe.LINKEDIN_URL not in html
        text = swe.build_text_email(digest, banner="social", note=self.NOTE)
        assert "See you in the new year" in text
        assert "Thanks & goodbye." in text
        assert swe.LINKEDIN_URL not in text

    def test_another_week_keeps_the_strip(self):
        digest = self._week("2027-01-11")
        html = swe.build_html_email(digest, banner="social", note=self.NOTE)
        assert "<!-- NOTE -->" not in html
        assert swe.LINKEDIN_URL in html
        assert "new year" not in swe.build_text_email(digest, banner="social", note=self.NOTE)


class TestCatchUp:
    """A digest reaching back over unsent weeks (the summer break) says so."""

    def _catch_up(self, **kw):
        return {
            **_digest(**kw),
            'period_start': '2026-12-21T00:00:00+11:00',
            'period_end': '2027-01-17T23:59:59.999999+11:00',
        }

    def test_a_week_is_this_week(self):
        assert not swe.is_catch_up(_digest())
        assert swe.span(_digest()) == 'this week'

    def test_a_catch_up_is_since_its_start(self):
        digest = self._catch_up()
        assert swe.is_catch_up(digest)
        assert swe.span(digest) == 'since 21 December'
        assert swe.span(digest, short=True) == 'since 21 Dec'

    def test_the_email_never_calls_it_a_week(self):
        digest = self._catch_up(new_deals=[{'merger_id': 'MN-1', 'merger_name': 'A – B'}])
        html = swe.build_html_email(digest, note=None)
        assert 'Catching up on' in html
        assert 'Your week in' not in html
        assert 'this week' not in html
        assert 'Since 21 December' in html
        text = swe.build_text_email(digest, note=None)
        assert 'this week' not in text and 'Week of' not in text
        assert swe.build_subject(digest).startswith('Merger digest since 21 December: 1 new deal')

    def test_the_lede_says_since(self):
        lede = swe.build_lede(swe._counts(self._catch_up(new_deals=[{'merger_id': 'MN-1'}])))
        assert 'since 21 December' in lede


# --- A Competition Tribunal decision leads the digest -------------------------

def _tribunal_decided(outcome='affirmed', stands='Not approved', **appeal):
    return {
        'merger_id': 'MN-01068',
        'merger_name': 'Coles – supermarket and liquor site in Kalgoorlie, WA',
        'accc_determination': 'Not approved',
        'appeal': {
            'status': 'concluded', 'outcome': outcome, 'effective_determination': stands,
            'concluded_date': '2026-12-22', 'tribunal_number': 'ACT 1 of 2026', **appeal,
        },
    }


def _catch_up(*decided, **rest):
    return {
        **_digest(**rest),
        'period_start': '2026-12-21T00:00:00+11:00',
        'period_end': '2027-01-10T23:59:59.999999+11:00',
        'deals_decided_by_tribunal': list(decided),
    }


def test_a_tribunal_decision_leads_the_subject_by_its_short_name():
    digest = _catch_up(_tribunal_decided(), new_deals=[_cleared('MN-2', 'X')])
    assert swe.build_subject(digest) == (
        'Merger digest since 21 December: Competition Tribunal affirms ACCC decision '
        'not to clear Coles – Kalgoorlie; 1 new deal'
    )


def test_a_tribunal_decision_opens_the_lede():
    import html

    lede = html.unescape(_text(swe.build_lede(swe._counts(
        _catch_up(_tribunal_decided('set_aside', 'Approved'))
    ))))
    assert lede.startswith(
        "The Competition Tribunal set aside the ACCC's decision and cleared Coles – Kalgoorlie. "
    )


def test_a_withdrawn_review_does_not_lead_anything():
    digest = _catch_up(_tribunal_decided('withdrawn', None))
    assert 'Tribunal' not in swe.build_subject(digest)
    assert 'Tribunal' not in _text(swe.build_lede(swe._counts(digest)))


@pytest.mark.parametrize('outcome, stands, conditions, chip, pill', [
    ('affirmed', 'Not approved', None, 'Refusal upheld', False),
    ('affirmed', 'Approved', None, 'Clearance upheld', False),
    ('set_aside', 'Approved', None, 'Cleared on appeal', False),
    ('set_aside', 'Approved', True, 'Cleared on appeal', True),
    ('varied', 'Approved', True, 'Cleared on appeal', True),
])
def test_the_tribunal_chip_says_what_stands(outcome, stands, conditions, chip, pill):
    entry = swe._tribunal_entry(
        _tribunal_decided(outcome, stands, effective_has_conditions=conditions)
    )
    assert swe._sentence(entry['chip_label']) == chip
    assert entry['with_conditions'] is pill


def test_the_text_email_opens_with_the_tribunal_decision():
    lines = swe.build_text_email(_catch_up(_tribunal_decided())).splitlines()
    assert 'Competition Tribunal affirms ACCC decision not to clear Coles – Kalgoorlie.' in lines[:6]


def test_deals_to_public_benefit_appear_in_html_and_text_bodies():
    pb_deal = {
        "merger_id": "MN-65005",
        "merger_name": "IAG – RAC Insurance",
        "stage": merger_status.PUBLIC_BENEFIT_STAGE,
        "public_benefit_application_date": "2026-10-12T12:00:00Z",
    }
    digest = {
        "period_start": "2026-10-12T00:00:00+11:00",
        "period_end": "2026-10-18T23:59:59+11:00",
        "new_deals_notified": [],
        "deals_cleared": [],
        "deals_referred_to_phase_2": [],
        "deals_to_public_benefit": [pb_deal],
        "deals_declined": [],
        "ongoing_phase_1": [],
        "ongoing_phase_2": [],
    }
    # The Decisions section alone: the scoreboard also says "To public benefit".
    decisions = swe.build_decisions(digest)
    assert "IAG – RAC Insurance" in decisions
    assert "To public benefit" in decisions
    assert "Public benefit application &middot; 12 Oct 2026" in decisions
    assert decisions in swe.build_html_email(digest)

    text = swe.build_text_email(digest)
    assert "TO PUBLIC BENEFIT PHASE" in text
    assert "IAG – RAC Insurance" in text
    assert "12 Oct 2026" in text


@pytest.mark.parametrize("determinations, detail, cell", [
    # A refusal is spelled out, though a chip would leave it unsaid elsewhere.
    ({"phase_1_determination": "Referred to phase 2", "phase_2_determination": "Not approved"},
     "Phase 2 determination: Not approved", "Not approved"),
    # A conditional Phase 1 clearance can be challenged too.
    ({"phase_1_determination": "Approved", "phase_2_determination": None},
     "Phase 1 determination: Approved", "Approved"),
    ({}, "", "N/A"),
])
def test_public_benefit_application_shows_the_challenged_determination(determinations, detail, cell):
    digest = _digest()
    digest["deals_to_public_benefit"] = [{
        "merger_id": "MN-65005",
        "merger_name": "IAG – RAC Insurance",
        "stage": merger_status.PUBLIC_BENEFIT_STAGE,
        "public_benefit_application_date": "2026-10-12T12:00:00Z",
        **determinations,
    }]
    [entry] = swe._decision_entries(digest)
    assert entry["detail"] == detail
    assert detail in swe.build_decisions(digest)

    section = swe.build_text_email(digest).split("TO PUBLIC BENEFIT PHASE")[1]
    row = next(line for line in section.splitlines() if line.startswith("IAG – RAC Insurance"))
    assert [c.strip() for c in row.split("|")] == ["IAG – RAC Insurance", "12 Oct 2026", cell]


@pytest.mark.parametrize("bucket, heading, determination", [
    ("deals_cleared", "MERGERS APPROVED", "Approved"),
    ("deals_declined", "MERGERS DECLINED", "Not approved"),
])
def test_text_email_falls_back_to_phase_2_determination_date(bucket, heading, determination):
    digest = _digest()
    digest[bucket] = [{
        "merger_id": "MN-65005",
        "merger_name": "IAG – RAC Insurance",
        "stage": merger_status.PUBLIC_BENEFIT_STAGE,
        # The application clears the headline determination and its date.
        "determination_publication_date": None,
        "phase_2_determination_date": "2026-03-04T12:00:00Z",
        "phase_2_determination": determination,
    }]
    text = swe.build_text_email(digest)
    row = next(
        line for line in text.split(heading)[1].splitlines()
        if line.startswith("IAG – RAC Insurance")
    )
    assert row.split("|")[1].strip() == "4 Mar 2026"


@pytest.fixture
def auckland_host():
    """Run on a host east of Sydney, then put the process's zone back."""
    if not hasattr(time, "tzset"):
        pytest.skip("needs time.tzset")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("TZ", "Pacific/Auckland")
        time.tzset()
        yield
    time.tzset()


def test_format_date_keeps_a_bare_calendar_day_on_a_host_east_of_sydney(auckland_host):
    assert swe.format_date("2026-12-22") == "22 Dec 2026"
    assert swe.format_date("2026-07-15") == "15 Jul 2026"
    # One that does carry a zone is still converted: 14:00Z is the next day.
    assert swe.format_date("2026-12-22T14:00:00Z") == "23 Dec 2026"
