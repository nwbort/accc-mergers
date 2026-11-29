"""Site questions — ``faq.json``.

Hand-written, like the merger commentary and the quarterly report's brief:
the source is ``data/processed/faq.json`` and this module only checks it and
passes it through. It is a generated file rather than a constant in the page
so that answering a new question is editing JSON and pushing, with no React
in the way.

The checks are the point of having a module at all. A duplicate or missing
`id` would silently break the anchors the rest of the site links to
(``/faq#follow-a-merger`` from the Australia Merged deck), and an empty file
would ship a page with a heading and nothing under it — both of which should
fail the build rather than the reader.
"""

import re

#: An id has to survive being a URL fragment and a DOM id.
ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def generate(faq: dict) -> dict:
    """Return the faq.json payload from the hand-written source."""
    questions = faq.get("questions") or []
    seen: set[str] = set()
    items = []

    for i, entry in enumerate(questions):
        where = f"faq.json question {i + 1}"
        question_id = (entry.get("id") or "").strip()
        question = (entry.get("question") or "").strip()
        answer = [p.strip() for p in (entry.get("answer") or []) if p and p.strip()]

        if not ID_PATTERN.match(question_id):
            raise ValueError(
                f"{where}: id {question_id!r} is not a usable anchor. Use "
                f"lowercase letters, digits and single hyphens."
            )
        if question_id in seen:
            raise ValueError(
                f"{where}: id {question_id!r} is already used. Ids are the "
                f"page's anchors, so two of them break the link to one."
            )
        if not question:
            raise ValueError(f"{where} ({question_id}) has no question.")
        if not answer:
            raise ValueError(f"{where} ({question_id}) has no answer.")

        seen.add(question_id)
        items.append({"id": question_id, "question": question, "answer": answer})

    if not items:
        raise ValueError(
            "faq.json has no questions, and /faq is a real route in the "
            "sitemap. Add one, or take the page out."
        )

    return {"items": items, "count": len(items)}
