"""How close is a new paper to a group's topic (F9)? This is the ONE place that decides, so F3 can improve it.

Contract: score_papers(topics, candidates) takes the topic text of each thesis and the papers found for it, and returns,
for each thesis, one score per paper in the same order, from 0.0 (unrelated) to 1.0 (the same). F9 turns a score into a
percentage and alerts when it reaches ALERT_PERCENT.

The default scorer needs no extra packages: TF-IDF cosine over words, so two texts are close when they share the same
rare words. F3's originality check will use sentence embeddings (pgvector); when it lands, replace the body of
score_papers with a call to it (keep the signature) and F9 gets better matches, with nothing else to change.
"""

import math
import re
from collections import Counter

from app.services.paper_sources import Paper

ALERT_PERCENT = 30  # a paper at or above this similarity raises an alert
QUERY_WORDS = 8  # how many words of a topic are sent to the outside search services

_STOP = set(
    """a about above after again all also am an and any are as at be because been before being below between both but by can
    could did do does doing down during each few for from further had has have having he her here hers him his how i if in into
    is it its itself just me more most my no nor not now of off on once only or other our out over own same she should so some
    such than that the their them then there these they this those through to too under until up use used uses using very was
    we were what when where which while who whom why will with within without would you your
    paper study studies approach approaches propose proposed proposes present presented presents based result results method
    methods methodology show shows shown showed novel new work works research thesis system systems model models data
    analysis analyze analyse performance evaluate evaluated evaluation experiment experiments experimental demonstrate
    demonstrates effective effectively improve improves improved proposed existing existed several various however thus
    can may also one two three first second well high higher low lower large small different""".split()
)


def _stem(word: str) -> str:
    for suffix in ("ations", "ation", "ings", "ing", "ies", "ied", "es", "ed", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)] + ("y" if suffix in ("ies", "ied") else "")
    return word


def _words(text: str) -> list[tuple[str, str]]:
    """(the word as written, its stem) for every word that says something: no stop words, no tiny words."""
    return [(w, _stem(w)) for w in re.findall(r"[a-z][a-z0-9\-]{2,}", text.lower()) if w not in _STOP]


def tokens(text: str) -> list[str]:
    return [stem for _, stem in _words(text)]


def keywords(title: str, abstract: str = "", n: int = QUERY_WORDS) -> str:
    """The few words that stand for a topic: its title's words first, then the abstract's most repeated ones, as written
    (a search service stems them itself). Only these leave the app (to OpenAlex or arXiv), never the abstract itself."""
    from_abstract = _words(abstract)
    common = Counter(stem for _, stem in from_abstract)
    first_seen = {stem: word for word, stem in reversed(from_abstract)}
    chosen: dict[str, str] = {}  # stem -> word, so "network" and "networks" count once
    for word, stem in _words(title) + [(first_seen[stem], stem) for stem, _ in common.most_common()]:
        chosen.setdefault(stem, word)
        if len(chosen) == n:
            break
    return " ".join(chosen.values())


def _vector(counts: Counter, idf: dict[str, float]) -> dict[str, float]:
    vec = {w: (1 + math.log(c)) * idf.get(w, 1.0) for w, c in counts.items()}
    norm = math.sqrt(sum(v * v for v in vec.values()))
    return {w: v / norm for w, v in vec.items()} if norm else {}


def score_papers(topics: dict[int, str], candidates: dict[int, list[Paper]]) -> dict[int, list[float]]:
    """topics: thesis id -> its text (title and abstract). candidates: thesis id -> the papers found for it."""
    def counts(title: str, body: str) -> Counter:
        # A title says more than a sentence of the abstract, so its words count twice.
        return Counter(tokens(title) * 2 + tokens(body))

    topic_counts = {tid: counts(*text.split("\n", 1) if "\n" in text else (text, "")) for tid, text in topics.items()}
    paper_counts = {tid: [counts(p.title, p.abstract) for p in papers] for tid, papers in candidates.items()}
    # Words that appear in many texts say little; weigh each word by how rare it is across everything in this run.
    docs = list(topic_counts.values()) + [c for cs in paper_counts.values() for c in cs]
    df = Counter(w for d in docs for w in d)
    idf = {w: math.log((len(docs) + 1) / (n + 1)) + 1 for w, n in df.items()}
    scores = {}
    for tid, papers in candidates.items():
        topic = _vector(topic_counts[tid], idf)
        scores[tid] = [sum(v * paper.get(w, 0.0) for w, v in topic.items()) for paper in map(lambda c: _vector(c, idf), paper_counts[tid])]
    return scores
