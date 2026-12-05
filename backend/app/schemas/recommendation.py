from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.thesis import PersonOut
from app.services.paper_sources import author_key

MAX_INTERESTS = 10
MAX_TAG_CHARS = 40
MAX_TOPIC = 1000


class TopicIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    topic: str = Field(min_length=10, max_length=MAX_TOPIC)  # what the group wants to work on, in its own words


class ProfileIn(BaseModel):
    interests: list[str] = Field(default_factory=list, max_length=MAX_INTERESTS)
    openalex_author: str | None = Field(None, max_length=200)  # an OpenAlex author ID or ORCID iD, bare or as a link

    @field_validator("interests")
    @classmethod
    def clean_tags(cls, v: list[str]) -> list[str]:
        tags = list(dict.fromkeys(t.strip().lower() for t in v if t.strip()))
        if any(len(t) > MAX_TAG_CHARS or "," in t for t in tags):
            raise ValueError(f"Each interest must be {MAX_TAG_CHARS} characters or fewer, with no commas")
        return tags

    @field_validator("openalex_author")
    @classmethod
    def plain_author(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        key = author_key(v)
        if key is None:
            raise ValueError("Paste your OpenAlex author ID (like A5023888391) or your ORCID iD, or leave it empty")
        return key


class SyncOut(BaseModel):
    status: Literal["none", "waiting", "ok", "failed"]  # none: no OpenAlex ID given
    synced_at: datetime | None
    papers: int
    note: str  # why it failed, ready to show


class ProfileOut(BaseModel):
    interests: list[str]
    openalex_author: str | None
    sync: SyncOut
    max_interests: int = MAX_INTERESTS
    max_tag_chars: int = MAX_TAG_CHARS


class ResearchRowOut(PersonOut):
    interests: int  # how many they listed
    has_author: bool
    sync: SyncOut


class ResearchOut(BaseModel):
    faculty: list[ResearchRowOut]
    waiting: int  # profiles whose papers are about to be fetched


class EvidencePaper(BaseModel):
    title: str
    url: str  # empty when OpenAlex gave no plain http(s) link
    year: int | None
    similarity: int  # 0 to 100


class SuggestionOut(BaseModel):
    supervisor: PersonOut
    score: int  # 0 to 100: how close their closest paper or interests are to the topic
    level: Literal["strong match", "good match", "possible match"]
    basis: Literal["papers", "interests"]  # what the score rests on
    free_slots: int | None  # None = no limit applies to them
    load: int
    papers: list[EvidencePaper]  # their closest papers, closest first
    interests: list[str]  # their listed interests that share words with the topic


class SuggestionsOut(BaseModel):
    suggestions: list[SuggestionOut]  # best first; only supervisors with room
    considered: int  # supervisors with room and some research on file
    full: int  # supervisors left out because they are full
    without_research: int  # supervisors with room but nothing on file, so they cannot be matched
    min_score: int
