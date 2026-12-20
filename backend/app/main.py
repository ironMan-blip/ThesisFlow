import asyncio
import inspect
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, OperationalError
from starlette.concurrency import run_in_threadpool

from app.controllers import novelty_controller, account_controller, auth_controller, expense_controller, extension_controller, group_controller, meeting_controller, milestone_controller, notification_controller, proposal_controller, recommendation_controller, review_controller, rubric_controller, semester_controller, supervision_controller, thesis_controller, work_log_controller
from app import virus_scan
from app.config import settings
from app.database import SessionLocal, get_db
from app.deps import user_for_token
from app.rate_limit import rate_limit
from app.security import request_token
from app.services import novelty_service, account_service, auth_service, notification_service, progress_service, research_service, supervision_service

# Only uploads are bigger than this, and only signed-in students upload.
ANONYMOUS_BODY_LIMIT = 64 * 1024


# Scheduled deletes run at most this long after their 7-day wait ends.
DELETION_CHECK_SECONDS = 300
# clamd's first start (signature download) can take minutes: retry every 10 s for up to 10 minutes.
SCANNER_WARM_UP_TRIES, SCANNER_WARM_UP_RETRY_SECONDS = 60, 10
log = logging.getLogger(__name__)


def _run_due_deletions() -> None:
    with SessionLocal() as db:
        accounts = account_service.run_due_deletions(db)
        signups = account_service.purge_lapsed_signups(db)
    if accounts:
        log.info("Scheduled deletions ran: %s accounts", accounts)
    if signups:
        log.info("Lapsed sign-ups removed: %s", signups)


async def _deletion_loop() -> None:
    # In the app process, not a separate worker: the demo runs as one backend container. Row locks keep it safe
    # if more processes ever run it.
    while True:
        try:
            await run_in_threadpool(_run_due_deletions)
        except Exception:
            log.exception("Running scheduled deletions failed; trying again next round")
        await asyncio.sleep(DELETION_CHECK_SECONDS)


def _advance_overdue_requests() -> None:
    with SessionLocal() as db:
        moved = supervision_service.advance_overdue(db)
    if moved:
        log.info("Supervisor requests with no answer moved on: %s groups", moved)


async def _request_loop() -> None:
    # A supervisor who doesn't answer within the reply window is skipped: the group's next choice is asked.
    while True:
        try:
            await run_in_threadpool(_advance_overdue_requests)
        except Exception:
            log.exception("Moving overdue supervisor requests on failed; trying again next round")
        await asyncio.sleep(DELETION_CHECK_SECONDS)


# Reminders and waiting emails (F14) go out at most this long after they are due.
NOTIFICATION_CHECK_SECONDS = 60


def _send_notifications() -> None:
    # Each on its own, so a failing reminder run never holds back the emails of every other alert.
    for job in (notification_service.send_reminders, notification_service.send_emails):
        try:
            with SessionLocal() as db:
                job(db)
        except Exception:
            log.exception("%s failed; trying again next round", job.__name__)


async def _notification_loop() -> None:
    # Runs every minute, or at once when an email that can't wait (a verification code) is queued.
    queued = asyncio.Event()
    loop = asyncio.get_running_loop()
    notification_service.on_queued = lambda: loop.call_soon_threadsafe(queued.set)  # called from request threads
    while True:
        queued.clear()
        try:
            await run_in_threadpool(_send_notifications)
        except Exception:
            log.exception("Sending reminders and emails failed; trying again next round")
        try:
            await asyncio.wait_for(queued.wait(), NOTIFICATION_CHECK_SECONDS)
        except TimeoutError:
            pass


NOVELTY_CHECK_SECONDS = 60


def _run_novelty_checks() -> None:
    with SessionLocal() as db:
        ran = novelty_service.work(db)
    if ran:
        log.info("Novelty check finished")


async def _novelty_loop() -> None:
    # Runs the weekly check when it is due, and any check the coordinator asked for. The searches are slow outside calls,
    # so they run in a worker thread, and a failure here never stops the app.
    while True:
        try:
            await run_in_threadpool(_run_novelty_checks)
        except Exception:
            log.exception("Novelty check failed; trying again next round")
        await asyncio.sleep(NOVELTY_CHECK_SECONDS)


def _fetch_supervisor_research() -> None:
    with SessionLocal() as db:
        fetched = research_service.work(db)
    if fetched:
        log.info("Supervisor research fetched for %s profiles", fetched)


async def _research_loop() -> None:
    # Fetches each supervisor's papers from OpenAlex: soon after they change their profile, then every week. A few per
    # round, in a worker thread; a failure here never stops the app (suggestions use what is already cached).
    while True:
        try:
            await run_in_threadpool(_fetch_supervisor_research)
        except Exception:
            log.exception("Fetching supervisor research failed; trying again next round")
        await asyncio.sleep(NOVELTY_CHECK_SECONDS)


async def _warm_up_scanner() -> None:
    # In the background, so startup never waits on clamd. It may still be loading signatures, so keep trying.
    stored = Path(settings.upload_dir, "proposals").glob("*.pdf")
    sample = max(stored, key=lambda p: p.stat().st_mtime, default=None)
    for _ in range(SCANNER_WARM_UP_TRIES):
        try:
            await run_in_threadpool(virus_scan.warm_up, sample)
            log.info("Virus scanner is warm")
            return
        except virus_scan.ScannerUnavailable:
            await asyncio.sleep(SCANNER_WARM_UP_RETRY_SECONDS)
    log.warning("Virus scanner never answered at startup; the first upload will warm it")


@asynccontextmanager
async def lifespan(_: FastAPI):
    with SessionLocal() as db:
        auth_service.ensure_admin(db)
        progress_service.ensure_semester(db)
    tasks = [asyncio.create_task(_deletion_loop()), asyncio.create_task(_request_loop()), asyncio.create_task(_notification_loop()), asyncio.create_task(_novelty_loop()), asyncio.create_task(_research_loop()), asyncio.create_task(_warm_up_scanner())]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(title="ThesisFlow API", lifespan=lifespan)
app.middleware("http")(rate_limit)

def _signed_in(token: str) -> bool:
    # Same session source as the routes, so a dependency override of get_db (tests) applies here too.
    got = app.dependency_overrides.get(get_db, get_db)()
    if not inspect.isgenerator(got):
        return user_for_token(got, token) is not None
    try:
        return user_for_token(next(got), token) is not None
    finally:
        got.close()


@app.middleware("http")
async def limit_body(request: Request, call_next):
    # The server reads the whole body to disk before the upload's own size check runs, so refuse huge ones up front.
    # FastAPI parses the body before auth runs, so a chunked body (no Content-Length) could stream forever
    # anonymously. Browsers always send Content-Length, so refuse chunked bodies outright.
    if "transfer-encoding" in request.headers:
        return JSONResponse(status_code=411, content={"detail": "Content-Length is required"})
    size = request.headers.get("content-length", "")
    # 1 MB on top of the PDF limit for the title, abstract and form overhead.
    if size.isdigit() and int(size) > (settings.max_upload_mb + 1) * 1024 * 1024:
        return JSONResponse(status_code=413, content={"detail": f"Upload is larger than {settings.max_upload_mb} MB"})
    # Auth runs after the body is parsed, so check the token here before anyone can make the server spool a big upload.
    if size.isdigit() and int(size) > ANONYMOUS_BODY_LIMIT:
        token = request_token(request)
        # Full check (logout, password change, approval), not just the signature: the DB call runs off the event loop.
        try:
            signed_in = bool(token) and await run_in_threadpool(_signed_in, token)
        except OperationalError as exc:  # exception handlers don't cover middleware
            return await database_unavailable(request, exc)
        if not signed_in:
            return JSONResponse(status_code=401, content={"detail": "Sign in to upload"})
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    # Registered last, so it runs outermost and also covers the 411/413/429 replies above.
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"  # an uploaded "PDF" is never run as HTML or script
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        # API replies are JSON or PDF downloads, never pages. Not on /docs: Swagger UI needs its CDN scripts.
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    return response

# No CORS: the browser only talks to the Vite dev server, which proxies /api here.
# Register each feature's router here.
app.include_router(auth_controller.router)
app.include_router(account_controller.router)
app.include_router(proposal_controller.router)
app.include_router(review_controller.router)
app.include_router(milestone_controller.router)
app.include_router(thesis_controller.router)
app.include_router(group_controller.router)
app.include_router(meeting_controller.router)
app.include_router(expense_controller.router)
app.include_router(supervision_controller.router)
app.include_router(novelty_controller.router)
app.include_router(recommendation_controller.router)
app.include_router(semester_controller.router)
app.include_router(notification_controller.router)
app.include_router(work_log_controller.router)
app.include_router(rubric_controller.router)
app.include_router(extension_controller.router)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    # One readable sentence instead of pydantic's error list, so the UI can show it as-is.
    err = exc.errors()[0]
    field = err["loc"][-1] if err["loc"] else "request"
    msg = err["msg"].removeprefix("Value error, ")
    return JSONResponse(status_code=422, content={"detail": f"{field}: {msg}"})


@app.exception_handler(DataError)
async def bad_value(_: Request, exc: DataError):
    # Postgres refused a value no schema catches: a NUL character in text, or an id past the integer range.
    log.info("Database refused a value: %s", exc.orig)
    return JSONResponse(status_code=422, content={"detail": "request: contains a value the server can't store"})


@app.exception_handler(OperationalError)
async def database_unavailable(_: Request, exc: OperationalError):
    # Postgres down or restarting: say so (503) instead of a bare 500, so the UI shows a clear message.
    log.error("Database unavailable: %s", exc.orig)
    return JSONResponse(
        status_code=503,
        content={"detail": "ThesisFlow can't reach its database right now. Try again in a moment."},
        headers={"Retry-After": "5"},
    )
