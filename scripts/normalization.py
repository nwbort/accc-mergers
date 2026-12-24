"""
Shared normalization functions for ACCC merger data processing.

This module contains common data normalization functions used across multiple
scripts in the data processing pipeline to ensure consistent behavior and
avoid code duplication.
"""

import re

from scripts.constants import merger_status

# Unicode dash-like characters the ACCC site uses interchangeably for the same
# wording (e.g. an event title scraped with an en dash '–' can reappear later
# with a plain hyphen '-'). Comparisons that need to recognise the "same"
# title across scrapes should normalize through this first.
_DASH_CHARS = "‐‑‒–—―−"


def normalize_dashes(text: str) -> str:
    """Replace en/em dashes and other unicode dash variants with a plain hyphen '-'."""
    if not text:
        return text
    return re.sub(f"[{_DASH_CHARS}]", "-", text)


# A determination event's wording at the end of a matter's name, with whatever
# separates it from the name ("A - B Phase 1 determination", "A - B - Phase 2
# Determination").
_DETERMINATION_SUFFIX = re.compile(
    rf"[\s:{_DASH_CHARS}-]+phase\s+[12]\s+determination\s*$", re.IGNORECASE
)


def clean_merger_name(name: str | None) -> str | None:
    """
    Strip a trailing "Phase 1 determination" from a matter's name.

    The ACCC sometimes gives the matter page the title meant for its
    determination event (MN-85068, "Galderma - ZO Skin Health Phase 1
    determination"). Only for matter names: event titles rightly end this way.
    """
    if not name:
        return name
    return _DETERMINATION_SUFFIX.sub("", name)


_REFUSAL_RE = re.compile(r'\bnot[\s-]*approved\b|\b(?:un|dis)approved\b')


def normalize_determination(determination: str) -> str | None:
    """
    Normalize determination strings to cleaner, standardized values.

    This function standardizes various ACCC determination formats into consistent
    values used throughout the application. It handles variations in capitalization
    and removes prefixes like "ACCC Determination".

    Args:
        determination: Raw determination string from ACCC data

    Returns:
        Normalized determination string, or None if input is empty

    Examples:
        >>> normalize_determination("ACCC Determination Approved")
        'Approved'
        >>> normalize_determination("Not approved")
        'Not approved'
        >>> normalize_determination("not opposed")
        'Not opposed'

    Note:
        The order of checks is important! "Not approved" must be checked BEFORE
        "Approved" to avoid substring matching bugs where "Not approved" would
        incorrectly match the "Approved" check.
    """
    if not determination:
        return None

    # Remove 'ACCC Determination' prefix (with or without space)
    determination = determination.replace('ACCC Determination', '').strip()
    # A non-breaking or doubled space in "Not approved" would otherwise miss the
    # refusal check below and match "approved", turning a refusal into a clearance
    determination = ' '.join(determination.split())

    # Normalize common patterns (case-insensitive)
    # IMPORTANT: Check for "not approved" BEFORE "approved" to avoid substring match
    det_lower = determination.lower()
    # Refusals phrased without the exact "not approved" ("Not-approved",
    # "Unapproved", "Disapproved") all contain "approved" and would otherwise
    # fall through to the clearance branch below.
    if (merger_status.NOT_APPROVED.lower() in det_lower
            or _REFUSAL_RE.search(det_lower)):
        return merger_status.NOT_APPROVED
    elif merger_status.APPROVED.lower() in det_lower:
        return merger_status.APPROVED
    elif merger_status.DECLINED.lower() in det_lower:
        return merger_status.DECLINED
    elif merger_status.NOT_OPPOSED.lower() in det_lower:
        return merger_status.NOT_OPPOSED

    return determination
