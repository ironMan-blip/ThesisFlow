"""The outside services are faked: a real OpenAlex or arXiv answer is replaced by one of the same shape."""
import json
from datetime import date

import httpx
import pytest

from app.config import settings
from app.services import paper_sources, topic_matching
from app.services.paper_sources import Paper, SourceError, SourcesUnavailable

OPENALEX = {
    "meta": {"count": 4},
    "results": [
        {
            "id": "https://openalex.org/W4399000001",
            "doi": "https://doi.org/10.1234/leaf.2026.1",
            "title": "  Rice leaf   disease identification\nwith deep learning ",
            "publication_date": "2026-11-20",
            "authorships": [{"author": {"display_name": n}} for n in ("Ana Roy", "Ben Das", "Cy Lee", "Di Fox")],
            "abstract_inverted_index": {"Rice": [0], "diseases": [1], "cut": [2], "yield": [3, 5], "the": [4], "badly.": [6]},
            "primary_location": {"landing_page_url": "https://journal.example/leaf"},
        },
        {  # no DOI: the landing page is the link; a javascript: link is never kept
            "id": "https://openalex.org/W4399000002", "doi": "javascript:alert(1)", "title": "Paper two",
            "publication_date": "2026-11-18", "authorships": [], "abstract_inverted_index": None,
            "primary_location": {"landing_page_url": "https://journal.example/two"},
        },
        {  # nothing safe to link to
            "id": "https://openalex.org/W4399000003", "doi": None, "title": "Paper three", "publication_date": "not a date",
            "authorships": None, "abstract_inverted_index": {"x": "bad"}, "primary_location": None,
        },
        {"id": "https://openalex.org/W4399000004", "title": None},  # no title: skipped
        {"title": "No id"},  # no id: skipped
        "garbage",
    ],
}

ARXIV = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2611.01234v1</id>
    <published>2026-11-20T18:00:01Z</published>
    <title>Plant  disease
      detection with CNNs</title>
    <summary>We train a network on leaf photographs.</summary>
    <author><name>Ana Roy</name></author><author><name>Ben Das</name></author>
  </entry>
  <entry>
    <id>http://arxiv.org/abs/2601.99999v2</id>
    <published>2026-01-05T09:00:00Z</published>
    <title>An older paper</title><summary>Too old.</summary><author><name>Old Author</name></author>
  </entry>
  <entry><id></id><title>No id</title></entry>
</feed>"""


def reply(monkeypatch, status=200, payload=None, content=None, record=None):
    def get(url, params=None, headers=None, timeout=None, follow_redirects=None):
        if record is not None:
            record.append((url, params, timeout))
        body = content if content is not None else json.dumps(payload).encode()
        return httpx.Response(status, content=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(paper_sources.httpx, "get", get)


def test_openalex_answer_is_read_and_made_safe(monkeypatch):
    sent = []
    monkeypatch.setattr(settings, "openalex_mailto", "demo@bracu.ac.bd")
    reply(monkeypatch, payload=OPENALEX, record=sent)
    papers = paper_sources.openalex("rice leaf disease", date(2026, 11, 1), 25)

    url, params, timeout = sent[0]
    assert url == "https://api.openalex.org/works" and timeout == paper_sources.TIMEOUT_SECONDS
    assert (params["search"], params["filter"], params["per-page"], params["mailto"]) == ("rice leaf disease", "from_publication_date:2026-11-01", 25, "demo@bracu.ac.bd")

    assert [p.source_id for p in papers] == ["W4399000001", "W4399000002", "W4399000003"]  # bad rows skipped
    first = papers[0]
    assert first == Paper(
        "openalex", "W4399000001", "Rice leaf disease identification with deep learning", "Ana Roy, Ben Das, Cy Lee et al.",
        date(2026, 11, 20), "https://doi.org/10.1234/leaf.2026.1", "Rice diseases cut yield the yield badly.",
    )
    assert papers[1].url == "https://journal.example/two"  # the javascript: DOI is dropped
    assert (papers[2].published_on, papers[2].authors, papers[2].abstract) == (None, "", "")
    assert papers[2].url == "https://openalex.org/W4399000003"  # falls back to the work's own page


def test_openalex_asks_without_a_contact_address_when_none_is_set(monkeypatch):
    sent = []
    monkeypatch.setattr(settings, "openalex_mailto", None)
    reply(monkeypatch, payload={"results": []}, record=sent)
    assert paper_sources.openalex("x", None, 5) == []
    assert "mailto" not in sent[0][1] and "filter" not in sent[0][1]


@pytest.mark.parametrize("make", [
    lambda m: reply(m, status=429, payload={}),
    lambda m: reply(m, status=503, content=b"down"),
    lambda m: reply(m, content=b"<html>not json</html>"),
    lambda m: m.setattr(paper_sources.httpx, "get", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectTimeout("slow"))),
    lambda m: reply(m, content=b"x" * (paper_sources.MAX_RESPONSE_BYTES + 1)),
])
def test_a_source_that_cannot_answer_raises_a_source_error(monkeypatch, make):
    make(monkeypatch)
    with pytest.raises(SourceError):
        paper_sources.openalex("x", None, 5)


def test_arxiv_answer_is_read_and_old_papers_are_dropped(monkeypatch):
    sent = []
    reply(monkeypatch, content=ARXIV, record=sent)
    papers = paper_sources.arxiv("plant disease detection leaf images extra words more words", date(2026, 11, 1), 25)
    params = sent[0][1]
    assert params["search_query"] == "all:plant AND all:disease AND all:detection AND all:leaf AND all:images AND all:extra"
    assert (params["sortBy"], params["max_results"]) == ("submittedDate", 25)
    assert papers == [Paper(
        "arxiv", "2611.01234v1", "Plant disease detection with CNNs", "Ana Roy, Ben Das", date(2026, 11, 20),
        "http://arxiv.org/abs/2611.01234v1", "We train a network on leaf photographs.",
    )]
    reply(monkeypatch, content=ARXIV)
    assert len(paper_sources.arxiv("x", None, 25)) == 2  # no date given: nothing is dropped for age


def test_arxiv_that_sends_garbage_is_a_source_error(monkeypatch):
    reply(monkeypatch, content=b"<feed><entry>")
    with pytest.raises(SourceError):
        paper_sources.arxiv("x", None, 5)


def test_search_falls_back_to_the_next_source_and_reports_when_all_are_down():
    calls = []

    def first(query, since, limit):
        calls.append("first")
        raise SourceError("HTTP 503")

    def second(query, since, limit):
        calls.append("second")
        return [Paper("arxiv", "1", "T", "", None, "", "")]

    def third(query, since, limit):
        calls.append("third")
        return []

    assert [p.source_id for p in paper_sources.search_papers("q", sources=(first, second, third))] == ["1"]
    assert calls == ["first", "second"]  # the first source that answers wins
    with pytest.raises(SourcesUnavailable) as err:
        paper_sources.search_papers("q", sources=(first, first))
    assert str(err.value) == "first: HTTP 503; first: HTTP 503"


TOPIC = (
    "Plant disease detection from leaf images using convolutional neural networks\n"
    "We build a mobile application that identifies common crop diseases in Bangladesh from photographs of leaves. "
    "A convolutional neural network is trained on a dataset of tomato, potato and rice leaves and compared with "
    "transfer learning from pretrained models."
)
RELATED = [
    ("Tomato and potato leaf disease detection with convolutional neural networks",
     "A convolutional neural network is trained on leaf images of tomato and potato to detect crop diseases, compared against transfer learning with pretrained models."),
    ("Deep learning for automated rice leaf disease identification",
     "Rice diseases reduce crop yield. We train convolutional neural networks on photographs of rice leaves and apply transfer learning from pretrained models to classify disease types."),
    ("Leaf disease detection using convolutional neural networks", ""),
]
UNRELATED = [
    ("A survey of convolutional neural networks for image classification",
     "We review convolutional neural network architectures for image classification benchmarks such as ImageNet and their training techniques."),
    ("Soil moisture sensing for rice irrigation scheduling",
     "We design a low-cost sensor network to measure soil moisture and schedule irrigation of rice fields in Bangladesh."),
    ("Quantum error correction with surface codes",
     "We study the threshold of surface codes for superconducting qubits under realistic noise models."),
]


def scores(items):
    papers = [Paper("openalex", str(i), t, "", None, "", a) for i, (t, a) in enumerate(items)]
    return [round(s * 100) for s in topic_matching.score_papers({1: TOPIC}, {1: papers})[1]]


def test_close_papers_reach_the_alert_level_and_others_do_not():
    assert all(s >= topic_matching.ALERT_PERCENT for s in scores(RELATED))
    assert all(s < topic_matching.ALERT_PERCENT for s in scores(UNRELATED))
    assert scores(UNRELATED)[-1] == 0  # nothing in common
    assert max(scores(RELATED)) > max(scores(UNRELATED)[:2]) * 2


def test_a_scorer_returns_one_score_per_paper_in_order_and_copes_with_nothing():
    assert topic_matching.score_papers({1: TOPIC}, {1: []}) == {1: []}
    assert topic_matching.score_papers({}, {}) == {}
    assert topic_matching.score_papers({1: ""}, {1: [Paper("openalex", "1", "x", "", None, "", "")]}) == {1: [0.0]}
    mixed = scores(UNRELATED[:1] + RELATED[:1] + UNRELATED[2:])
    assert mixed[1] > mixed[0] > mixed[2]


def test_a_search_sends_real_words_and_never_the_abstract():
    title, abstract = TOPIC.split("\n", 1)
    query = topic_matching.keywords(title, abstract)
    assert query == "plant disease detection leaf images convolutional neural networks"  # as written, not stemmed
    assert len(query.split()) <= topic_matching.QUERY_WORDS
    assert "Bangladesh" not in query and "tomato" not in query.split()
    assert topic_matching.keywords("The Use of the Methods", "") == ""  # nothing that says anything
    assert len(topic_matching.keywords("A B C", "alpha beta gamma delta " * 5, n=3).split()) == 3
