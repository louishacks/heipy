"""`law.article`: the exact text of an article of the Civil Code, the Code of Obligations
or the Criminal Code, from the pinned Fedlex snapshot (`peritus.law`)."""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from peritus import law
from peritus.result import Source, ValueKind
from peritus.rules import FEDLEX, OFFICIAL_TEXT
from peritus.tools.registry import ToolRegistry


class ArticleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: law.Code = Field(
        description="CC = Civil Code (ZGB), CO = Code of Obligations (OR), "
        "CP = Criminal Code (StGB)"
    )
    article: str = Field(
        description="Article number as written in the code, e.g. 335c, 41, 260bis",
        min_length=1,
        max_length=20,
    )
    language: law.Language = Field(default="fr", description="Language of the text")


class Paragraph(BaseModel):
    num: str
    text: str


class ArticleOutput(BaseModel):
    code: law.Code
    code_title: str
    sr: str
    article: str
    citation: str
    language: law.Language
    title: str | None
    text: str
    paragraphs: list[Paragraph]
    repealed: bool
    consolidation: dt.date
    url: str
    sources: list[Source]


def get_article(params: ArticleInput) -> ArticleOutput:
    """Exact text of one article of the CC, CO or CP (consolidated version on Fedlex)."""
    a = law.article(params.code, params.article, params.language)
    abbr = {"de": {"CC": "ZGB", "CO": "OR", "CP": "StGB"}}.get(a.language, {}).get(a.code, a.code)
    word = "Art." if a.language == "de" else "art."
    return ArticleOutput(
        code=a.code,
        code_title=law.CODES[a.code][a.language],
        sr=a.sr,
        article=a.article,
        citation=f"{word} {a.article} {abbr}",
        language=a.language,
        title=a.title,
        text=a.text,
        paragraphs=[Paragraph(**p) for p in a.paragraphs],
        repealed=a.repealed,
        consolidation=a.consolidation,
        url=a.url,
        sources=[
            Source(
                url=a.url,
                institution=FEDLEX,
                dataset_id=f"SR {a.sr}",
                title=f"{law.CODES[a.code][a.language]}, art. {a.article} "
                f"(consolidated version of {a.consolidation.isoformat()})",
                retrieved_at=dt.datetime.fromisoformat(a.retrieved_at),
                period=f"in force from {a.consolidation.isoformat()}",
                licence=OFFICIAL_TEXT,
            )
        ],
    )


def register(registry: ToolRegistry) -> None:
    registry.tool("law.article", kind=ValueKind.RETRIEVED)(get_article)
