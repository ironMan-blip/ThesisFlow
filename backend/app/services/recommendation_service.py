"""Supervisor suggestions (F10): a group describes its topic, and gets the supervisors whose research is closest to it.

Only supervisors with room are suggested (F8: not full, approved, not leaving), and they are ranked by how close their
closest paper, or their listed interests, is to the topic. Everything is matched against what research_service has cached,
so a suggestion needs no internet, and the topic never leaves the app. Each suggestion shows its evidence: the papers
and interests behind the score, so a group can judge it. A supervisor with nothing on file cannot be matched, and the
answer says how many there are.

Scoring goes through topic_matching.score_papers, the same function F9 uses, so when F3 gives it semantic (embedding)
search, suggestions improve with no change here.
"""

from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.supervision import FacultyPaper, FacultyProfile
from app.schemas.recommendation import EvidencePaper, SuggestionOut, SuggestionsOut
from app.schemas.thesis import PersonOut
from app.services import research_service, supervision_service, topic_matching
from app.services.paper_sources import Paper

MIN_SCORE = 10  # a supervisor below this is not suggested
MAX_SUGGESTIONS = 10
EVIDENCE = 3  # papers shown per supervisor
MIN_WORDS = 2  # a topic needs at least this many meaningful words
LEVELS = (("strong match", 50), ("good match", 25), ("possible match", 0))


def suggest(db: Session, topic: str) -> SuggestionsOut:
    topic = " ".join(topic.split())
    topic_words = set(topic_matching.tokens(topic))
    if len(topic_words) < MIN_WORDS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "topic: describe it in a few more words")

    options = supervision_service.options(db)
    room = {o.id: o for o in options if not o.full}
    profiles = {p.user_id: p for p in db.scalars(select(FacultyProfile).where(FacultyProfile.user_id.in_(room)))}
    cached: dict[int, list[FacultyPaper]] = {}
    for paper in db.scalars(select(FacultyPaper).where(FacultyPaper.faculty_id.in_(room))):
        cached.setdefault(paper.faculty_id, []).append(paper)

    # One list of texts to score: each supervisor's papers, and their interests as one short text.
    items: list[tuple[int, str, Paper, object]] = []
    for faculty_id in room:
        for p in cached.get(faculty_id, []):
            as_paper = Paper("openalex", p.source_id, p.title, "", date(p.year, 1, 1) if p.year else None, p.url, p.abstract)
            items.append((faculty_id, "paper", as_paper, p))
        listed = research_service.tags(profiles.get(faculty_id))
        if listed:
            items.append((faculty_id, "interests", Paper("interests", str(faculty_id), ", ".join(listed), "", None, "", ""), listed))
    scores = topic_matching.score_papers({0: topic}, {0: [paper for _, _, paper, _ in items]})[0] if items else []

    best: dict[int, dict] = {}
    for (faculty_id, kind, _, payload), raw in zip(items, scores):
        entry = best.setdefault(faculty_id, {"paper": 0, "interests": 0, "papers": []})
        percent = round(raw * 100)
        entry[kind] = max(entry[kind], percent)
        if kind == "paper" and percent > 0:
            entry["papers"].append(EvidencePaper(title=payload.title, url=payload.url, year=payload.year, similarity=percent))

    suggestions = []
    for faculty_id, entry in best.items():
        score = max(entry["paper"], entry["interests"])
        if score < MIN_SCORE:
            continue
        option = room[faculty_id]
        suggestions.append(
            SuggestionOut(
                supervisor=PersonOut.model_validate(option.model_dump()),  # just the person, without the load numbers
                score=score,
                level=next(name for name, floor in LEVELS if score >= floor),
                basis="papers" if entry["paper"] >= entry["interests"] and entry["paper"] > 0 else "interests",
                free_slots=None if option.limit is None else max(0, option.limit - option.load),
                load=option.load,
                papers=sorted(entry["papers"], key=lambda e: -e.similarity)[:EVIDENCE],
                interests=[t for t in research_service.tags(profiles.get(faculty_id)) if topic_words & set(topic_matching.tokens(t))],
            )
        )
    suggestions.sort(key=lambda s: (-s.score, s.supervisor.full_name))
    with_research = {faculty_id for faculty_id, *_ in items}
    return SuggestionsOut(
        suggestions=suggestions[:MAX_SUGGESTIONS],
        considered=len(with_research),
        full=len(options) - len(room),
        without_research=len(room) - len(with_research),
        min_score=MIN_SCORE,
    )

