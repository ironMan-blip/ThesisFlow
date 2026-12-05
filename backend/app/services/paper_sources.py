"""Where published research comes from (F9), shared with F3 (the originality check).

Two free outside services, tried in order: OpenAlex, then arXiv as the backup. If both are down, search_papers raises
SourcesUnavailable and the caller carries on without them: nothing in the app depends on these services being up.

F3 can call search_papers(query) to fetch papers for a proposal; F9 calls it with `since` to fetch only new ones.
Everything a source returns is third-party data, so only plain http(s) links are kept and text is length-limited.
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable

import httpx

from app.config import settings

TIMEOUT_SECONDS = 10
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
OPENALEX_URL = "https://api.openalex.org/works"
ARXIV_URL = "https://export.arxiv.org/api/query"
ATOM = "{http://www.w3.org/2005/Atom}"
MAX_TITLE, MAX_AUTHORS, MAX_SUMMARY, MAX_URL = 500, 300, 800, 500


class SourceError(Exception):
    """One source could not answer: down, too slow, rate-limited or sent something unreadable."""


class SourcesUnavailable(Exception):
    """Every source failed."""


@dataclass(frozen=True)
class Paper:
    source: str  # "openalex" or "arxiv"
    source_id: str  # the source's own ID, so a paper is never alerted twice
    title: str
    authors: str  # a few names, ready to show
    published_on: date | None
    url: str  # plain http(s), or empty
    abstract: str  # may be empty


Source = Callable[[str, date | None, int], list[Paper]]  # (query, since, limit) -> papers; raises SourceError


def _clean(text: str | None, limit: int) -> str:
    return re.sub(r"\s+", " ", text or "").strip()[:limit]


def _link(url: str | None) -> str:
    # A paper's link comes from outside the app: only http(s) is kept, so it can never be a javascript: link.
    url = (url or "").strip()
    return url[:MAX_URL] if url.lower().startswith(("https://", "http://")) else ""


def _names(names: list[str]) -> str:
    names = [n for n in (_clean(n, 80) for n in names) if n]
    return _clean(", ".join(names[:3]) + (" et al." if len(names) > 3 else ""), MAX_AUTHORS)


def _day(text: str | None) -> date | None:
    try:
        return datetime.fromisoformat((text or "").replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _get(url: str, params: dict) -> httpx.Response:
    headers = {"User-Agent": "ThesisFlow/1.0 (university thesis project)"}
    try:
        res = httpx.get(url, params=params, headers=headers, timeout=TIMEOUT_SECONDS, follow_redirects=False)
    except httpx.HTTPError as exc:
        raise SourceError(f"{type(exc).__name__}") from None
    if res.status_code != 200:
        raise SourceError(f"HTTP {res.status_code}")
    if len(res.content) > MAX_RESPONSE_BYTES:
        raise SourceError("answer too large")
    return res


def _abstract(inverted: dict | None) -> str:
    """OpenAlex sends an abstract as {word: [positions]}; put the words back in order."""
    if not isinstance(inverted, dict):
        return ""
    slots: dict[int, str] = {}
    for word, positions in inverted.items():
        for pos in positions if isinstance(positions, list) else []:
            if isinstance(pos, int) and 0 <= pos < 20_000:
                slots[pos] = str(word)
    return " ".join(slots[i] for i in sorted(slots))


OPENALEX_FIELDS = "id,doi,title,publication_date,authorships,abstract_inverted_index,primary_location"
AUTHOR_ID = re.compile(r"^A\d{4,12}$")  # an OpenAlex author ID
ORCID = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")


def _openalex_papers(params: dict) -> list[Paper]:
    """Ask OpenAlex's works endpoint and read what it sends back."""
    params = {**params, "select": OPENALEX_FIELDS}
    if settings.openalex_mailto:
        params["mailto"] = settings.openalex_mailto  # OpenAlex's "polite pool": faster, more reliable answers
    try:
        works = _get(OPENALEX_URL, params).json().get("results", [])
    except ValueError:
        raise SourceError("unreadable answer") from None
    papers = []
    for w in works if isinstance(works, list) else []:
        if not isinstance(w, dict) or not w.get("id") or not _clean(w.get("title"), 1):
            continue
        location = w.get("primary_location") if isinstance(w.get("primary_location"), dict) else {}
        authors = [(a.get("author") or {}).get("display_name") or "" for a in w.get("authorships") or [] if isinstance(a, dict)]
        papers.append(
            Paper(
                source="openalex",
                source_id=str(w["id"]).rsplit("/", 1)[-1][:255],
                title=_clean(w["title"], MAX_TITLE),
                authors=_names(authors),
                published_on=_day(w.get("publication_date")),
                url=_link(w.get("doi")) or _link(location.get("landing_page_url")) or _link(w["id"]),
                abstract=_clean(_abstract(w.get("abstract_inverted_index")), MAX_SUMMARY * 4),
            )
        )
    return papers


def openalex(query: str, since: date | None, limit: int) -> list[Paper]:
    params = {"search": query, "per-page": limit}
    if since:
        params["filter"] = f"from_publication_date:{since.isoformat()}"
    return _openalex_papers(params)


def author_key(text: str) -> str | None:
    """What a person pasted as their OpenAlex author ID or ORCID iD (bare, or as a link), made plain; None if it is neither."""
    t = re.sub(r"^(https?://)?(www\.)?(openalex\.org/(authors/)?|orcid\.org/)", "", text.strip().rstrip("/"), flags=re.I).upper()
    return t if AUTHOR_ID.match(t) or ORCID.match(t) else None


def openalex_author_works(author: str, limit: int) -> list[Paper]:
    """One researcher's most recent papers, for F10's supervisor suggestions. `author` is anything author_key accepts."""
    key = author_key(author)
    if key is None:
        raise SourceError("not an OpenAlex author ID or an ORCID iD")
    flt = f"author.id:{key}" if AUTHOR_ID.match(key) else f"author.orcid:{key}"
    return _openalex_papers({"filter": flt, "sort": "publication_date:desc", "per-page": limit})


def arxiv(query: str, since: date | None, limit: int) -> list[Paper]:
    terms = " AND ".join(f"all:{t}" for t in query.split()[:6])
    params = {"search_query": terms, "sortBy": "submittedDate", "sortOrder": "descending", "max_results": limit}
    try:
        root = ET.fromstring(_get(ARXIV_URL, params).content)
    except ET.ParseError:
        raise SourceError("unreadable answer") from None
    papers = []
    for e in root.findall(f"{ATOM}entry"):
        ident, title = _clean(e.findtext(f"{ATOM}id"), 255), _clean(e.findtext(f"{ATOM}title"), MAX_TITLE)
        published = _day(e.findtext(f"{ATOM}published"))
        if not ident or not title or (since and (published is None or published < since)):
            continue  # arXiv has no date filter: older papers are dropped here
        papers.append(
            Paper(
                source="arxiv",
                source_id=ident.rsplit("/abs/", 1)[-1][:255],
                title=title,
                authors=_names([a.findtext(f"{ATOM}name") or "" for a in e.findall(f"{ATOM}author")]),
                published_on=published,
                url=_link(ident),
                abstract=_clean(e.findtext(f"{ATOM}summary"), MAX_SUMMARY * 4),
            )
        )
    return papers


SOURCES: tuple[Source, ...] = (openalex, arxiv)  # the first that answers wins


def search_papers(query: str, since: date | None = None, limit: int = 25, sources: tuple[Source, ...] | None = None) -> list[Paper]:
    """Published papers matching `query`, newest first where the source can sort. Raises SourcesUnavailable if all fail."""
    failures = []
    for source in sources or SOURCES:
        try:
            return source(query, since, limit)
        except SourceError as exc:
            failures.append(f"{source.__name__}: {exc}")
    raise SourcesUnavailable("; ".join(failures))
