"""Tests for stripping determination wording off a matter's name."""

import pytest
from bs4 import BeautifulSoup

from scripts.extract_mergers import _extract_basic_info
from scripts.normalization import clean_merger_name


@pytest.mark.parametrize("raw, expected", [
    ("Galderma - ZO Skin Health Phase 1 determination", "Galderma - ZO Skin Health"),
    ("Galderma - ZO Skin Health - Phase 1 Determination", "Galderma - ZO Skin Health"),
    ("Galderma \u2013 ZO Skin Health \u2013 Phase 2 determination ", "Galderma \u2013 ZO Skin Health"),
    ("Galderma - ZO Skin Health", "Galderma - ZO Skin Health"),
    # Only at the end, and never the whole name.
    ("Phase 1 determination Pty Ltd - Target", "Phase 1 determination Pty Ltd - Target"),
    ("Phase 1 determination", "Phase 1 determination"),
    ("", ""),
    (None, None),
])
def test_clean_merger_name(raw, expected):
    assert clean_merger_name(raw) == expected


def test_extraction_cleans_the_page_title():
    soup = BeautifulSoup(
        '<h1 class="page-title"><span>Galderma - ZO Skin Health Phase 1 determination</span></h1>',
        "lxml",
    )
    assert _extract_basic_info(soup)["merger_name"] == "Galderma - ZO Skin Health"
