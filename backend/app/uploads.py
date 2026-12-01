"""Upload safety shared by proposals and receipts: the folder files live in, the virus scan, and the PDF check."""

import logging
from pathlib import Path

from fastapi import HTTPException, status
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

from app import virus_scan
from app.config import settings

CHUNK = 1024 * 1024
# Content a PDF viewer could run or hand to the OS: scripts, launch actions, attached files, XFA forms.
# /EF holds a file spec's embedded file (e.g. in a FileAttachment annotation); /3DD a 3D model, which can carry scripts.
ACTIVE_KEYS = {"/JS", "/JavaScript", "/EmbeddedFiles", "/EmbeddedFile", "/EF", "/XFA", "/RichMedia", "/3DD"}
# /GoToR opens another file: a UNC path (\\host\share) makes Windows send the reader's login hash to that host.
# Sound, Movie and Rendition play embedded media, more parser surface in the reader for no proposal content.
ACTIVE_ACTIONS = {
    "/JavaScript", "/Launch", "/ImportData", "/GoToE", "/GoToR", "/RichMediaExecute", "/SubmitForm",
    "/Sound", "/Movie", "/Rendition",
}
# Annotations that hold or play media, attached files or 3D models.
MEDIA_ANNOTATIONS = {"/Sound", "/Movie", "/Screen", "/FileAttachment", "/3D"}
LINK_SCHEMES = ("http://", "https://", "mailto:")
# Bounds the object walk, so a crafted file with millions of tiny objects can't tie up a worker.
MAX_PDF_OBJECTS = 200_000
log = logging.getLogger(__name__)


def folder(name: str) -> Path:
    """The upload folder for one kind of file ("proposals", "receipts"), made if missing."""
    path = Path(settings.upload_dir) / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def scan(path: Path) -> None:
    """Refuse a file ClamAV flags. Fails closed: with no scanner, nothing is stored unchecked."""
    try:
        found = virus_scan.scan(path)
    except virus_scan.ScannerUnavailable as exc:
        log.error("Virus scan unavailable, upload refused: %s", exc)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "The virus scanner isn't ready, so uploads are paused. Try again in a few minutes",
            headers={"Retry-After": "30"},
        ) from None
    if found:
        log.warning("Upload refused, ClamAV found %s", found)
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"This file contains malware ({found}), so it wasn't stored"
        )


def _web_link(uri: object) -> bool:
    # Allowlist, not blocklist: file:, smb:, \\host and OS protocol handlers (ms-msdt:, ...) all open more than a page.
    text = uri.decode("latin-1") if isinstance(uri, bytes) else str(uri or "")
    return text.strip().lower().startswith(LINK_SCHEMES)


def _goto_only(open_action: object) -> bool:
    # What LaTeX and Word write: a page to open at (a destination array) or a GoTo action with nothing chained after it.
    if isinstance(open_action, ArrayObject):
        return True
    if not isinstance(open_action, DictionaryObject) or "/S" not in open_action:
        return False
    return open_action["/S"] == "/GoTo" and "/Next" not in open_action  # [], not .get: resolves an indirect /S


def _refuse(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)


def check_pdf(path: Path) -> None:
    """Refuse anything a PDF reader can't open, an encrypted file (it can't be checked), or one with active content.
    Then replace the file with a clean rewrite of what was checked."""
    try:
        reader = PdfReader(path, strict=False)
        if reader.is_encrypted:
            raise _refuse("PDF must not be password-protected")
        if len(reader.pages) == 0:
            raise ValueError("no pages")
        # Walk everything reachable from the trailer, as a viewer would; escaped and compressed names come out decoded.
        stack, seen = [reader.trailer], set()
        while stack:
            obj = stack.pop()
            if isinstance(obj, IndirectObject):
                if (obj.idnum, obj.generation) in seen:
                    continue
                seen.add((obj.idnum, obj.generation))
                if len(seen) > MAX_PDF_OBJECTS:
                    raise ValueError("too many objects")
                stack.append(obj.get_object())
            elif isinstance(obj, DictionaryObject):
                # obj["/S"], not .get: it resolves an indirect /S, which viewers follow too.
                action = obj["/S"] if "/S" in obj else None
                subtype = obj["/Subtype"] if "/Subtype" in obj else None
                if ACTIVE_KEYS.intersection(obj) or action in ACTIVE_ACTIONS or subtype in MEDIA_ANNOTATIONS:
                    raise _refuse("PDF must not contain scripts, attached files, media or interactive forms")
                if "/AA" in obj or ("/OpenAction" in obj and not _goto_only(obj["/OpenAction"])):
                    # Actions that run without a click (on open, on page view, on hover) could call a web link and
                    # tell the uploader when and from where the supervisor opened the file. Clicked links stay allowed.
                    raise _refuse("PDF must not run actions by itself when opened; links must only open when clicked")
                if action == "/URI" and not _web_link(obj["/URI"] if "/URI" in obj else None):
                    raise _refuse("PDF links must be web (http or https) or email (mailto) links")
                stack.extend(dict.values(obj))  # raw values, so references are walked once via `seen`
            elif isinstance(obj, ArrayObject):
                stack.extend(list.__iter__(obj))
        # Store pypdf's rewrite, not the upload: it holds only what was walked above, so a viewer that reads the
        # file differently (an orphan object, an older revision) can't find anything the check never saw.
        out = path.with_suffix(".tmp")
        try:
            with out.open("wb") as f:
                PdfWriter(clone_from=reader).write(f)
            out.replace(path)
        finally:
            out.unlink(missing_ok=True)
    except HTTPException:
        raise
    except Exception:  # pypdf raises many kinds of errors on broken files
        raise _refuse("File must be a PDF") from None
