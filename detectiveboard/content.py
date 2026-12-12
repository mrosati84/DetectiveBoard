"""Static marketing content: the indexable page registry and homepage FAQ.

``CONTENT_PAGES`` is the single source of truth for the static, indexable
pages served by the content blueprint. The sitemap is generated from
``indexable_pages()`` so a page added here is routed and listed in one place.
"""

from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Literal

from markupsafe import Markup

from detectiveboard.updates import UpdatePost, load_updates

PageKind = Literal["home", "landing", "index", "guide"]


@dataclass(frozen=True)
class ContentPage:
    """A static, indexable page.

    ``name`` is short link text used in breadcrumbs, the footer and the guides
    index; each template still defines its own ``<title>`` and description.
    """

    path: str
    endpoint: str
    template: str
    kind: PageKind
    name: str
    summary: str
    published: date | None = None
    updated: date | None = None


HOME_PAGE = ContentPage(
    path="/",
    endpoint="pages.home",
    template="home.html",
    kind="home",
    name="Home",
    summary="The free online detective board.",
)

CONTENT_PAGES: tuple[ContentPage, ...] = (
    ContentPage(
        path="/detective-board-template",
        endpoint="content.detective_board_template",
        template="content/detective_board_template.html",
        kind="landing",
        name="Detective board templates",
        summary=(
            "Four example detective boards — murder mystery, true crime, novel "
            "plot and RPG campaign — to copy for your own case."
        ),
    ),
    ContentPage(
        path="/compare",
        endpoint="content.compare",
        template="content/compare.html",
        kind="landing",
        name="Compare",
        summary=(
            "An honest comparison of DetectiveBoard, Miro, Milanote and "
            "Obsidian Canvas for building an online detective board."
        ),
        published=date(2026, 12, 12),
        updated=date(2026, 12, 12),
    ),
    ContentPage(
        path="/ttrpg-detective-board",
        endpoint="content.ttrpg_detective_board",
        template="content/ttrpg_detective_board.html",
        kind="landing",
        name="Tabletop RPG detective board",
        summary=(
            "Track NPCs, factions, clues and session threads on a free online "
            "detective board built for tabletop RPG campaigns."
        ),
        published=date(2026, 12, 12),
        updated=date(2026, 12, 12),
    ),
    ContentPage(
        path="/detective-board-for-writers",
        endpoint="content.detective_board_for_writers",
        template="content/detective_board_for_writers.html",
        kind="landing",
        name="Detective board for writers",
        summary=(
            "Map character motives, clues, red herrings and chapter timelines "
            "on a free online detective board for mystery and fiction writers."
        ),
        published=date(2026, 12, 12),
        updated=date(2026, 12, 12),
    ),
    ContentPage(
        path="/true-crime-detective-board",
        endpoint="content.true_crime_detective_board",
        template="content/true_crime_detective_board.html",
        kind="landing",
        name="True crime detective board",
        summary=(
            "Organize persons of interest, chronological timelines, sightings "
            "and sources on a free online detective board for true crime research."
        ),
        published=date(2026, 12, 12),
        updated=date(2026, 12, 12),
    ),
    ContentPage(
        path="/guides/",
        endpoint="content.guides_index",
        template="content/guides_index.html",
        kind="index",
        name="Guides",
        summary="Guides to building and using a detective board.",
    ),
    ContentPage(
        path="/guides/how-to-make-a-detective-board",
        endpoint="content.how_to_make_a_detective_board",
        template="content/guides/how_to_make_a_detective_board.html",
        kind="guide",
        name="How to make a detective board",
        summary=(
            "Build a detective board step by step: the classic cork board with "
            "pins and red string, and the faster online version."
        ),
        published=date(2026, 11, 14),
        updated=date(2026, 11, 14),
    ),
)


UPDATES_INDEX_PAGE = ContentPage(
    path="/updates/",
    endpoint="content.updates_index",
    template="content/updates_index.html",
    kind="index",
    name="Updates",
    summary="Product updates, new features, and improvements to DetectiveBoard.",
)


def indexable_pages(
    updates_dir: Path | str | None = None,
) -> tuple[ContentPage | UpdatePost, ...]:
    """Every page that should be indexed and listed in the sitemap."""
    published_updates = load_updates(updates_dir, include_drafts=False)
    updates_index = (
        replace(UPDATES_INDEX_PAGE, updated=published_updates[0].date)
        if published_updates
        else UPDATES_INDEX_PAGE
    )
    return (HOME_PAGE, *CONTENT_PAGES, updates_index, *published_updates)


def guides() -> tuple[ContentPage, ...]:
    return tuple(page for page in CONTENT_PAGES if page.kind == "guide")


def page_for(endpoint: str) -> ContentPage:
    all_static = (HOME_PAGE, *CONTENT_PAGES, UPDATES_INDEX_PAGE)
    return next(page for page in all_static if page.endpoint == endpoint)


@dataclass(frozen=True)
class FaqEntry:
    """A question shown on the homepage and mirrored in ``FAQPage`` JSON-LD."""

    question: str
    answer: Markup


HOME_FAQ: tuple[FaqEntry, ...] = (
    FaqEntry(
        question="What is a detective board?",
        answer=Markup(
            "A detective board is a cork board where investigators pin photos, "
            "notes and clues, then connect related items with red string to "
            "reveal patterns. You may also know it as an investigation board, "
            "evidence board, suspect board, crime board or conspiracy board. "
            "DetectiveBoard is the online version: the same cork board and red "
            "string, without the pins in your fingers."
        ),
    ),
    FaqEntry(
        question="Is it really free?",
        answer=Markup(
            "Yes. DetectiveBoard is free to use, with no ads and no premium tier."
        ),
    ),
    FaqEntry(
        question="Do I need a template to get started?",
        answer=Markup(
            "No — a blank board is all you need. If you want inspiration, browse "
            'our <a href="/detective-board-template">detective board templates</a> '
            "for a murder mystery, a true crime case, a novel plot and an RPG "
            "campaign."
        ),
    ),
    FaqEntry(
        question="What about my privacy?",
        answer=Markup(
            "Your boards are private to your account. We don’t use tracking "
            "cookies or ads — only an essential HttpOnly session cookie to keep "
            "you signed in, plus anonymous, aggregate visit counts so we know "
            "the site is being used."
        ),
    ),
    FaqEntry(
        question="Can other people see or edit my boards?",
        answer=Markup(
            "Only if you choose to. You can create a revocable read-only share "
            "link so others can follow your reasoning, or invite collaborators "
            "by username to edit the same board together in real time with live "
            "cursors."
        ),
    ),
    FaqEntry(
        question="Can I export my detective board?",
        answer=Markup(
            "Yes. You can export any board directly from your browser as a PNG "
            "image, a printable PDF, or a scalable SVG, with or without the "
            "cork background."
        ),
    ),
    FaqEntry(
        question="What can I put on a board?",
        answer=Markup(
            "Pin resizable evidence cards with photos and notes, resizable "
            "sticky notes, sagging red yarn connections, and hand-drawn board "
            "symbols (arrows, circles, crosses, stars and more) in multiple "
            "colors."
        ),
    ),
    FaqEntry(
        question="Does it work on my phone?",
        answer=Markup(
            "DetectiveBoard runs in any modern browser, though a bigger screen "
            "gives your investigation more room to breathe."
        ),
    ),
)
