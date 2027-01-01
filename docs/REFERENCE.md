# ThesisFlow reference

The full details. For a short introduction, see the [README](../README.md).

A web platform for running undergraduate theses, built for CSE470 (Software Engineering) at BRAC University.

ThesisFlow brings the thesis process into one place: students submit their proposals and track deadlines, faculty sign up and review work, and a single coordinator runs the course (manages accounts, sets phase deadlines, decides deletion requests). The full requirements are in `docs/470_srs_g7.pdf`.

**Stack:** FastAPI + SQLAlchemy + Alembic, PostgreSQL 16 (pgvector), React + Vite + Tailwind + daisyUI, all run with Docker Compose.

## Feature list

Short list of everything ThesisFlow does. Full rules for each item are in [Features](#features).

**Roles and navigation**
- Three roles: student, faculty, coordinator (exactly one, created from `.env`).
- Each role sees only its own tools; the API returns the tool list.
- Fixed sidebar on desktop, slide-out drawer on phones.
- Dashboard "up next" panel: waiting requests to decide, else the nearest deadline with time left.
- Each page's rules fold away under a "How this works" toggle; on long pages, success and error messages float at the bottom of the screen and can be dismissed.

**Accounts and login**
- Sign up as student or faculty with name, email, 8-digit ID number and password (faculty also give unique initials). Students must use a `@g.bracu.ac.bd` email, faculty a `@bracu.ac.bd` one.
- Strong password rules; case-insensitive unique email; unique ID number.
- Log in with ID number + password; session in an HttpOnly cookie (24 h default), CSRF-guarded by an `X-ThesisFlow` header; login and sign-up refuse cross-site requests.
- Every sign-up verifies its email with a 6-digit code; the right code approves the account at once and logs in. Unverified sign-ups cannot log in.
- Change your password under **Account** (needs the current one); forgot it? **Forgot password?** on the login page emails a 6-digit reset code (30 min; 10 wrong tries a day). Either way every older session ends.
- Unverified sign-ups lapse after 30 min, undecided ones 48 h after verifying (and are told by email); either way the same email can register again.
- Fake mail for testing: `.test` addresses (all seed accounts, and sign-ups at `@g.bracu.test` / `@bracu.test`) get their mail in a fake inbox, Mailpit at http://localhost:8025, never a real one.
- A delete the owner asks for (an account or a proposal version) needs a written reason and the coordinator's approval (an account deletion also needs the owner's password, so a stolen session can't ask alone). It then runs **7 days after the approval**; within those 7 days only the coordinator can cancel it. The coordinator's own account deletes run at once.
- Coordinator **Accounts** page: list, filter by role, search by ID prefix, delete an account at once (with a reason, emailed to the owner).
- Deleting a user keeps their thesis, proposal versions and PDFs as an archive.
- The coordinator, and faculty who accepted a group whose thesis isn't completed or dropped, cannot be deleted.

**Thesis groups**
- Student requests a group with a supervisor; the supervisor accepting forms it (thesis active, ID like `T12345678`).
- A co-supervisor (optional) can only be added to a formed group, and joins once both they and the supervisor accept.
- Student can cancel a pending request and choose again.
- P1 registration window per semester (coordinator can set it for any semester); only registered groups can upload for P1.
- Faculty see theses they supervise or co-supervise. The coordinator never sees individual theses: they run semesters and accounts.

**Deadlines and phases**
- Three phases P1, P2, P3; coordinator sets due date/time, grace days (0–7) and late penalty %/day (0–100) per phase.
- Live status per phase: not set, open, in grace, closed, with countdown.
- Students see their own submission status: on time, late, or not submitted, with late days and penalty (capped at 100%).
- One phase per semester: submitting moves the student P1 → P2 → P3 next semester.
- Missed deadline freezes the account (warning shown during grace; extending the deadline lifts it).
- Frozen students can request a restart; once approved, they start fresh at P1 next semester (old thesis archived).
- P3 deferral by the supervisor (panel members later): once = P3 again, twice = frozen, never = completed.
- **Start next semester** (coordinator) applies progression, keeps deadlines and opens a new P1 registration week.
- Deadline extensions (F15): a group asks for up to 14 more days; its supervisor's decision is final; one per deadline.

**Proposal submission**
- Upload title, abstract and PDF to the current phase while its grace period is open.
- Real PDF check (by content: starts with `%PDF-`, `%%EOF` in the last 1 KB) and size limit (`MAX_UPLOAD_MB`, 20 MB default; oversized requests get `413` early).
- Numbered versions (v1, v2, …), newest first, with download links.
- Every upload is a new version, an identical re-upload included (up to 20 per phase).
- Every past version is kept (SRS F11). Nobody can delete a version: not the student, the supervisor or the coordinator.
- The first upload fixes the thesis title and abstract. A later upload with a different title or abstract is refused with "Wrong title" / "Wrong abstract". The group can change them **once**, by a request the supervisor must accept within **3 days**.
- Group members and coordinator can view and download versions.
- Uploads on one thesis are locked so version numbers never clash.

**Proposal review**
- Supervisor and joined co-supervisor comment on a section of the latest version (general, abstract, problem statement, objectives, methodology, timeline, references); group members reply.
- The supervisor approves the latest version, asks for changes or rejects it (a note is required for the last two).
- A new upload starts at "Awaiting review"; older versions keep their decision and comments.

**Notifications**
- Bell with unread alerts for every role; each alert can also be emailed (title and link only) over SMTP, e.g. free Gmail.
- Alerts for uploads, reviews, comments, deadlines, expenses, group invites, meetings and supervisor requests, plus deadline reminders.

**Expenses**
- A thesis group logs its costs (GPU or cloud time, datasets, hardware, printing) with an optional receipt (PDF, PNG or JPG, up to 5 MB); receipts are virus-scanned and PDFs checked like proposals.
- The coordinator sets one budget cap per group; a group is warned from 80% of it and an expense that would pass it is refused.
- The thesis's supervisor approves or rejects each expense (a rejection needs a reason); a cost summary exports to CSV.

**Security**
- Rate limits per minute: login 60 per IP, 10 failed tries per account per IP and 100 per account overall except from IPs that logged in to it before (right logins don't count), register 30 per IP, other API paths 300 per user (`429` over limit).
- Constant-time password check so IDs cannot be guessed by timing.
- Changing a password logs out every older session.
- Required secrets with no defaults; `JWT_SECRET` must be at least 32 characters.
- All rules, permissions and derived values live in the backend; the frontend only displays them.

**Dev and ops**
- One command start: `docker compose up` (frontend, backend, db, redis).
- Auto migrations and coordinator account sync on backend start.
- Seed script for a dev student and faculty; Swagger API docs; pytest suite; CI on PRs.

## Class Diagram

[![ThesisFlow class diagram](470_class_diagram_group7.png)](470_class_diagram_group7.svg)

Group 7's combined class diagram: Member 1's part (F1–F5: semester, archive, originality check, guidelines chat, health score), Member 2's part (F6–F10: groups & teammates, expenses, supervisor requests, novelty alerts, supervisor suggestions), Member 3's part (auth & accounts, F11–F15) and Member 4's part (F16–F20: progress log, experiment tracking, rubrics, defense scheduling, final grades). Each feature has its own colour (see the legend).

## Architecture

**Example — a student uploads a proposal PDF:**

1. Student picks a file on the **Proposal page**.
2. **client.js** sends `POST /api/proposals/mine/versions` (session cookie + `X-ThesisFlow` header).
3. **Controller** checks: logged in? a student?
4. **Service** checks PDF + size, saves the file, adds a version row.
5. Server replies with JSON; the page shows the new version list.

Run everything with `docker compose up` — it starts 4 containers: **frontend**, **backend**, **db**, **redis**. Secrets + coordinator account come from `.env` (no defaults). Tests: `pytest` in `backend/tests/`.

## Getting started

You only need [Docker](https://www.docker.com/) (with Docker Compose).

```bash
git clone https://github.com/ironMan-blip/ThesisFlow.git && cd ThesisFlow
cp .env.example .env                              # required: fill in every value
docker compose up --build                         # starts db, backend and frontend
docker compose exec backend python -m app.seed    # optional: fills the dev DB with test data (see app/seed.py)
```

The database lives in `~/.thesisflow/pgdata` on your Mac, not in a Docker volume, so it stays the same if you switch Docker engines (Docker Desktop, colima) or `docker context`. Only one engine can run it at a time: while one runs it, the database in another engine refuses to start (it says so in `docker compose logs db`) and starts by itself within 30 s of the first one stopping. Opening Docker Desktop makes it the default `docker context`; `docker context use <name>` switches back. To start over, stop the stack and delete that folder.

On start, the backend runs the database migrations (`alembic upgrade head`) and creates or updates the coordinator account.

| What | Where |
|------|-------|
| Web app | http://localhost:5174 |
| API docs (Swagger) | http://localhost:5174/docs (proxied; the backend has no host port) |
| Tests | `docker compose exec backend pytest` (backend), `cd frontend && npm test` (frontend, Vitest) |
| Database shell | `docker compose exec db psql -U thesisflow` |

### Dev logins

| Role | ID number | Password |
|------|-----------|----------|
| Student (seed) | `10000001` | `SEED_PASSWORD` |
| Faculty (seed) | `20000001` | `SEED_PASSWORD` |
| Coordinator | `ADMIN_ID_NUMBER` | `ADMIN_PASSWORD` |

### Configuration (`.env`)

Sensitive values have no defaults. The backend and `docker compose` refuse to start if one is missing.

| Variable | Default | Meaning |
|----------|---------|---------|
| `POSTGRES_USER` | required | Database user. Used to build `DATABASE_URL` in Docker. |
| `POSTGRES_PASSWORD` | required | Database password. Only applied when the database folder is first created. |
| `JWT_SECRET` | required | Secret used to sign login tokens, at least 32 characters (`openssl rand -hex 32`). |
| `ADMIN_NAME` | required | Coordinator display name. Set again on every backend start. |
| `ADMIN_EMAIL` | required | The one coordinator account. |
| `ADMIN_ID_NUMBER` | required | Coordinator login ID. Set again on every backend start. |
| `ADMIN_PASSWORD` | required | Coordinator password. Set again on every backend start. |
| `SEED_PASSWORD` | none | Password for the seed accounts. Only `app.seed` needs it. |
| `MAX_UPLOAD_MB` | `20` | Largest proposal PDF allowed. |
| `SMTP_HOST` | none | Primary SMTP server for notification emails (STARTTLS), e.g. `smtp.gmail.com`. Without it, emails are only logged. |
| `SMTP_PORT` | `587` | Primary SMTP port. |
| `FAKE_MAIL_HOST` / `FAKE_MAIL_PORT` | none (compose: `mailpit`), `1025` | Mail catcher for `.test` addresses (fake mail for testing). Set, sign-up also takes `@g.bracu.test` (students) and `@bracu.test` (faculty). |
| `SMTP_USER` / `SMTP_PASSWORD` | none | Primary SMTP login. For Gmail: the address and an [app password](https://myaccount.google.com/apppasswords) (needs 2-Step Verification). |
| `SMTP_SENDER` | `SMTP_USER` | Primary From address. Gmail only allows your own address or its aliases. |
| `SMTP_BACKUP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `_SENDER` | none, `587` | Backup SMTP server, used for any email the primary fails to send, e.g. Brevo's free relay `smtp-relay.brevo.com` with its SMTP login and key and a sender verified in Brevo. |
| `APP_URL` | `http://localhost:5174` | Where users open the app; emails link here. |
| `OPENALEX_MAILTO` | none | Optional. A contact email sent to OpenAlex so the weekly novelty check gets its faster "polite pool". Leave it out of shared demos: it names a person. |
| `JWT_EXPIRE_MINUTES` | `1440` | How long a login lasts (24 hours). |

## Features

There are three roles. Each one sees only its own tools in the navigation and on the dashboard; the API decides which tools a user gets.

| Role | Tools |
|------|-------|
| Student | Thesis group, Find a supervisor, Proposal, Proposal review, Deadlines, Expenses, Novelty alerts, Account |
| Faculty | Theses, Research profile, Proposal review, Deadlines, Expenses, Novelty alerts, Account |
| Coordinator | Deadlines, Supervisor allocation, Find a supervisor, Expense budget, Novelty checks, Accounts, Deletion requests, Restart requests |

Waiting work (deletion, restart, supervision, title change and expense requests, invitations, new related papers) reaches the user as a notification in the bell. The bell also has a "Waiting for you" list (`waiting` in `GET /api/notifications`), counted from the live data, so open work stays there until it is done, even after its alert is read; the red count is unread alerts plus waiting items. The top of the dashboard shows the next deadline (the student's own running phase, else the countdown that ends soonest, from `next_deadline` in `GET /api/milestones`) with days, or hours on the last day, left. The nav is a fixed sidebar on desktop and a slide-out drawer on phones.

Supervisor and panel member are not account roles. A supervisor is a faculty user linked to a thesis group; panel members will be linked to a defense.

### 1. Accounts and login

- Register with full name, email, an 8-digit ID number and password, as a **student** or **faculty**. Nobody can sign up as coordinator. The email must be a BRAC University one: `@g.bracu.ac.bd` for students, `@bracu.ac.bd` for faculty.
- Faculty must also give their **initials** (1 to 10 letters, stored in capitals, e.g. `ABK`), unique across faculty.
- Password rules: 8 to 128 characters, at least one uppercase letter, one lowercase letter and one number, no spaces.
- Emails are case-insensitive (stored lowercase) and must be unique.
- ID numbers are exactly 8 digits (`ID_DIGITS`; emailed codes are `CODE_DIGITS`, 6, both in `backend/app/models/user.py`) and must be unique across students and faculty. Log in with ID number and password.
- Login sets the JWT (valid 24 hours by default) as an HttpOnly, `SameSite=Strict` cookie (`tf_session`, path `/api`), so page scripts can't read it. The response body also carries the token for Swagger and API clients, which send it as `Authorization: Bearer`. Writes signed only by the cookie must carry `X-ThesisFlow: 1`, a header another site can't add (CSRF); without it they get a 403. Login and sign-up run before any session exists, so they refuse requests a browser marks as sent from another site (`Sec-Fetch-Site`); API clients send no such header and pass.
- **Coordinator account:** there is exactly one. It is created from `ADMIN_NAME` / `ADMIN_EMAIL` / `ADMIN_ID_NUMBER` / `ADMIN_PASSWORD` when the backend starts, and its password is reset to `ADMIN_PASSWORD` if it changed. Changing `ADMIN_ID_NUMBER` or `ADMIN_EMAIL` updates that same account; it never adds a second one.

### 2. Registration and email verification

- Every new account (student or faculty) starts **unapproved** and cannot log in.
- **Email verification:** registering emails a 6-digit code, and the page asks for it (`POST /api/auth/verify-email` with the ID number, password and code). The right code **approves the account at once** and the page logs straight in; there is no coordinator step. The code works until the sign-up lapses, **30 minutes** after registering; **Send a new code** (`POST /api/auth/verify-email/resend`) replaces it, at most once a minute. After **10 wrong codes** in all, the sign-up waits out its 30 minutes. Both calls need the password and count toward the login limits, so they can't be used to guess it. Only a keyed hash of the latest code is stored, and the code email is sent at once and dropped from the outbox once sent.
- Login with the right password before verifying opens the code form, or says the sign-up lapsed (register again).
- Registering with an ID number or email that is taken or still waiting for its code gives one shared message, so sign-up can't reveal who has an account. The real applicant learns the status by logging in.
- **Change password:** under **Account**, with the current password (`PUT /api/auth/password`, under the login limits). Every other session ends; this browser gets a fresh one. The coordinator's password is `ADMIN_PASSWORD` in `.env` and can't be changed here.
- **Forgot password:** **Forgot password?** on the login page. `POST /api/auth/password-reset` with the ID number emails a 6-digit code to the account's address and always answers the same, so it can't reveal which IDs exist (an ID that isn't 8 digits gets a 422, a format check only). `POST /api/auth/password-reset/confirm` with the ID, code and new password sets it and ends every session. A code works 30 minutes; a new one at most once a minute. Wrong codes count across codes: after 10, no new code is sent until a day after the last one, so asking again can't buy more guesses (at most 10 a day).
- An unverified sign-up holds its ID number, email and initials for its first **10 minutes**, so its owner has time to enter the code before anyone can knock it out. After that, a new sign-up with any of them replaces it, so nobody can keep an ID, email or initials from their owner by signing up with them and never verifying. A new sign-up with the same password under another email (a typo fixed) replaces it at once.
- A sign-up not verified within 30 minutes lapses: a new sign-up replaces it, and a background job removes it within 5 minutes, so no name, address or password hash is kept of someone without an account.

### 3. Account deletion

- Students and faculty can ask to delete their account under **Account**, and must write a reason (20 to 2000 characters) in a paragraph box. The coordinator can also delete any account directly from **Accounts** (see 4).
- Nothing is deleted straight away. The coordinator approves or rejects the request under **Deletion requests**. Approving starts a **7-day** wait, and the deletion runs when it ends. The account keeps working until then and shows the date and the reason.
- **Only the coordinator** can reject a request or cancel an approved deletion within the 7 days (the page lists every request, the reason and the date). The person who asked cannot take it back. 7 days passing without approval does nothing.
- A background job in the backend (`app.main`, every 5 minutes) runs deletions whose 7 days are over. It deletes the user. Their thesis, all its proposal versions and the PDF files are kept as an archive. If the account became undeletable during the wait (a faculty member took on a thesis), the deletion is dropped and the account kept.
- The coordinator account cannot be deleted. Neither can a faculty member who accepted a group, as supervisor or co-supervisor, until each such thesis is completed or dropped: not by them, not by the coordinator. Requests they haven't accepted don't keep them: when the deletion runs, group requests to them are dropped and co-supervisor invites withdrawn. While their deletion is approved nobody can pick them and they can't accept groups.

### 4. Account management (coordinator)

- **Accounts** lists every approved student and faculty account, with Students / Faculty tabs and a search by ID number prefix. Waiting sign-ups and the coordinator account are not listed.
- The coordinator can delete any listed account, with a reason. It runs **at once** (no 7-day wait), even if the owner's own request is waiting, under the same rules: the coordinator account and faculty with a live accepted thesis can't be deleted, and theses and versions are kept. The owner is emailed the reason.

### 5. Deadlines (phases P1, P2, P3)

- The thesis has three phases: **P1, P2, P3**. The coordinator sets, for each phase:
  - a **due date and time** (time defaults to 11:59 PM),
  - a **grace period** in days (0 to 7),
  - a **late penalty** in percent per day (0 to 100).
- A deadline must end (due date plus grace) in the future, and P1 can only be due after P1 registration closes.
- Once the due date has passed, the late penalty can only be lowered, never raised, so work already handed in late never costs more.
- A phase the coordinator closes refuses uploads, so it can't be closed while one of its deadlines is still running (a group held to it, grace not over), and it takes no new deadline until it is opened again. Starting a semester with a phase closed is refused the same way if a group that hasn't submitted still works to a running deadline in it. So no group is frozen for a deadline it couldn't upload to. A group with an approved extension can still upload until its own extended due date, phase closed or not.
- Phase deadlines are independent: any phase can be due before or after another. In one semester P1, P2 and P3 students each work to their own phase's deadline.
- Each semester has its own P1, P2 and P3 deadlines; the coordinator picks which semester to view and edit on **Deadlines**. A semester's deadlines fall in week 2 of the next one, so a group works to the deadline of the semester it registered for P1 in (or moved into its phase in), even after the next semester starts. New groups registering in the next semester get that semester's deadlines.
- Everyone sees each phase's status: **not set**, **open**, **in grace**, or **closed**, with a live countdown ("Due in" while open, "Grace ends in" during grace).
- Students also see, for their own phase (marked **Your phase**), their submission status:
  - **on time**, **late**, or **not submitted**,
  - **late days**: uploads during the grace period are accepted but late; every started day after the due date counts as a full day, and keeps counting until they submit. Grace over with no upload shows **not submitted** (a missed deadline, no late count). A student who couldn't upload (phase started after grace ended, or no accepted group registered for P1) gets no status for that deadline,
  - **penalty**: late days × penalty per day, capped at 100%.
- The latest upload for a phase is the one that counts.

### 6. Thesis groups and phase progression

- A student needs a **thesis group** to upload: a student group of 3 to 5 and a **supervisor** (faculty). Once the group has at least 3 members (all in the same phase, none frozen), **any member** sends the request on the **Thesis group** page; the thesis belongs to the whole group and every member shares it (uploads, deadlines, meetings). Any member can cancel the request or add a co-supervisor.
- **Membership:** until the group registers for P1, students can join (they share the group's thesis) or leave (they lose it; the last one out removes an unregistered request). Registering needs at least 3 members. **After P1 registration nobody joins or leaves**; only an approved restart (the student starts fresh with no group) or an account deletion takes a member out, and the others keep the thesis.
- **P1 registration:** students sign up, ask for a group, and faculty accept any time. But an accepted group can only **register for P1** (button on the Thesis group page) in the **first week of each semester** (from the semester rollover; the first one starts when the database is set up). The coordinator can change any semester's window on **Deadlines** (`PUT /api/milestones/registration` with `semester_id`); it must close before that semester's P1 is due. Only a registered group can upload for P1. A P1 group that didn't register has nothing due that semester and stays at P1; registration is cleared at every rollover.
- The supervisor accepts or declines under **Theses**. Accepting forms the group; groups can be formed at any time. The formed group then registers for P1, which makes it active and gives it its **thesis ID** (e.g. `T12345678`: "T" + 8 random digits, unique), kept from then on. Only then can it upload proposals. A decline, or the student cancelling while it waits, lets the student choose again.
- A **co-supervisor** (optional, faculty) can only be added once the group is formed, from **Thesis group**. They join only when **both** they and the supervisor accept (in either order, each under **Theses**). If either declines, or the student withdraws it first, the group stays as it is without a co-supervisor and the student can pick someone else. A co-supervisor who joined sees the thesis and its versions, but decides nothing.
- Every proposal version is stored under the thesis ID, so nothing is lost: deleting an account or restarting keeps the thesis and its versions as an archive. Faculty see the theses they supervise or co-supervise; the coordinator sees none.
- **One phase per semester.** A new student starts at **P1**. A student who submits their phase (late inside grace counts) moves to the next phase next semester: P1 → P2 → P3.
- **Missed deadline:** if grace ends with no upload, the account is **frozen**. The student can still log in, but cannot upload or form a group. During grace they see a warning with the freeze time. Extending the deadline lifts the freeze until the semester ends. A student who couldn't upload (phase started after the deadline closed, or a P1 group that didn't register) is not frozen; they wait for next semester.
- **Restart:** a frozen student can ask to restart at any time on the Thesis group page. Once the coordinator approves under **Restart requests**, the next semester rollover starts them fresh at P1. Asking is final: the account stays frozen even if the deadline is extended later (unless the coordinator rejects the request). At the rollover: the old thesis is archived, they have no group, and the next group gets a new thesis ID.
- **P3 deferral** (no panel members yet): after a P3 submission the thesis's **supervisor** can **defer** it under Theses (for now; panel members later) (and undo it until the semester ends). Removing the P3 submission undoes the deferral. Deferred once: P3 again next semester, and last semester's upload no longer counts. Deferred twice: the account is frozen. Not deferred: the thesis is **completed**.
- **Start next semester** (coordinator, on Deadlines) applies all of this, keeps every deadline (groups still working to one carry on) and opens a new week of P1 registration. The new semester's deadlines are set separately.

### 7. Proposal submission

- Uploads always go to the student's current phase, under their thesis ID, and only while that phase's timeline is set and its grace period has not ended.
- Students upload a proposal version with a **title** (1 to 255 characters), **abstract** (1 to 5000 characters) and a **PDF file**. Pasted no-break and other Unicode spaces read as plain spaces, line separators as line breaks, and soft hyphens are dropped (the same for names, comments, review notes and deletion reasons).
- The file must really be a PDF (its first bytes must be `%PDF-`, the name does not matter) and at most `MAX_UPLOAD_MB` (20 MB by default). A request whose `Content-Length` is over that limit plus 1 MB is refused (`413`) before its body is read. A request with no `Content-Length` (chunked) is refused (`411`).
- Files are streamed to `backend/uploads/proposals/` under a random name (`<uuid>.pdf`); the original name, size and SHA-256 are saved on the version row. Downloads get the original name back.
- If a student can't upload, the page shows the exact reason from the API (thesis complete, frozen, no group, supervisor hasn't accepted, not registered for P1, deadline not set, or deadline passed).
- Only the student uploads. The group (the student, the supervisor, and the co-supervisor once joined) can view and download its versions; the coordinator can't.
- Every upload becomes a new numbered version (v1, v2, …). The page lists all past versions, newest first, with a download link.
- Re-submitting the exact same PDF is a new version too, and it becomes the latest. Final submissions from earlier phases are never touched.
- Title and abstract: set by the first upload and stored on the thesis; every later upload (any phase) must match them exactly. To change them the student sends a request (new title and abstract) from **Proposal**. Only the thesis's **supervisor** can accept or reject it on **Theses**, and only within 3 days; after that it expires. A rejected or expired request can be sent again; once one is accepted, no more changes. When a request can't be sent, **Proposal** shows why (`title_change_block`). Versions uploaded before the change keep their old title and abstract; the first version after it shows a "Title changed" / "Abstract changed" badge.
- Versions are kept (SRS F11). Nobody can delete one, the supervisor and coordinator included. Each phase allows up to 20 versions, re-uploads included. At the cap, an upload is refused before the file is saved or scanned. Each student can try at most 30 uploads a minute, refused ones included (429).
- PDFs with scripts, attached files (in the document or on a page), media (sound, movie, screen), 3D models or XFA forms are refused (plain fill-in fields are allowed; their actions are checked like any other). A download name that isn't a plain `.pdf` name (hidden characters, a leading dot, another extension) is stored as `proposal.pdf`. So are PDFs that run actions by themselves (page or hover actions, or an open action other than "go to a page"): links must only open when clicked.
- Students see only their own theses. Only the thesis's group and its supervisors can download its versions, not the coordinator.
- Uploads on the same thesis are locked against each other, so version numbers never clash.

### 8. Security

- **Rate limiting** over a 60-second window (`backend/app/rate_limit.py`):
  - `/api/auth/login`: 60 per IP, plus 10 failed tries per ID number from one IP and 100 across all IPs (so one password can't be guessed from many IPs). IPs the account logged in from before skip the all-IPs cap, so guessing can't lock the owner out of their usual devices. A browser that logged in to an account before (its `tf_device` cookie) gets its own 60 for that account only; logins to any other account still count against the IP.
  - `/api/auth/register`: 30 per IP.
  - `/api/auth/verify-email` (and `/resend`): 60 per IP, plus login's per-account limits on the password.
  - Wrong emailed codes (sign-up and password reset): 100 a day per IP, and 20 a day per sign-up email from one IP across sign-ups, so registering again for fresh tries or guessing many emails at once doesn't add up, and guesses from elsewhere can't lock the owner out. `.test` addresses (Mailpit) don't count. A password reset from a browser that logged in to that account before (its `tf_device` cookie) skips the per-IP cap, so someone else on the same IP can't lock the owner out; the account's own 10 a day still apply.
  - Code emails (sign-up, resend, reset) to real addresses: 50 a day per IP, so nobody can use up the SMTP daily quota. `.test` addresses (Mailpit) don't count.
  - **Forgot password?** does its work after the reply is sent, so the reply's timing can't tell which IDs have accounts.
  - Review comments and replies: 20 a minute and 100 a day per user (each one emails everyone on the thesis, so this guards the SMTP daily quota).
  - Any other `/api/` path: 300 per logged-in user (per IP when not logged in), so users behind one shared IP don't block each other.
  - Over the limit returns `429` with a `Retry-After` header. Counters live in Redis, so they are shared by every backend process and survive restarts. Each process also counts in memory, so if Redis is down the app keeps working and limits still apply, and guesses made during the outage still count once Redis is back (Redis is retried every 10 seconds).
  - The Vite proxy overwrites `X-Forwarded-For` with the real client IP, so a client cannot dodge the limit by sending its own header. The backend port is bound to `127.0.0.1` only, because it trusts that header.
- **Passwords** are hashed with Argon2 (`pwdlib`). Login takes the same time whether the ID exists or not (a dummy hash is checked for unknown IDs), so IDs cannot be guessed from response time. Passwords longer than 128 characters are refused without hashing.
- **Tokens** are HS256 JWTs holding the user ID, an expiry and a short stamp of the password hash. Every request re-checks the stamp, so changing a password (for example `ADMIN_PASSWORD`) logs out all older sessions. Unapproved accounts are refused even with a token. The app's own page gets the token only as an HttpOnly cookie; Swagger and API clients also get it in the login reply.
- `JWT_SECRET` shorter than 32 characters stops the backend from starting.
- **No CORS**: the browser only talks to the Vite server, which forwards `/api` to the backend.
- **Outages**: every container restarts itself if it crashes. While Postgres is down the API answers `503` with a clear message (the UI shows it) and recovers on its own when Postgres is back.
- **Race safety**: group requests, P1 registration, uploads, deferrals and the semester rollover take row locks (`SELECT … FOR UPDATE`), so two requests at once can't both pass the same check. Parallel sign-ups with the same email, ID or initials get a clean `409`.

### 9. Error responses

- Every error is JSON `{"detail": "<one readable sentence>"}`. Validation errors (`422`) are turned into one sentence like `password: String should have at least 8 characters`, so the UI shows them as-is.
- Common codes: `401` bad or expired token, `403` wrong role or unapproved, `404` not found, `409` a rule blocks the action (the detail says which), `413` too large, `422` bad input, `429` rate limited.

### 10. Supervisor suggestions (F10)

- On **Find a supervisor** a student (or the coordinator, to place a group) types a topic in their own words and gets up to ten supervisors, closest first. Each shows a percentage and level (strong, good or possible match), how many places they have left, and the **evidence**: their closest papers (with links) or the listed interests that matched. The topic is matched inside the app and is never sent anywhere.
- **Only supervisors with room** are suggested (F8): approved, not leaving, and under their limit. The answer says how many full supervisors were left out and how many with room have shared nothing and so cannot be matched.
- On **Research profile** a supervisor lists up to ten interests and pastes their **OpenAlex author ID or ORCID iD** (bare or as a link). Their 50 most recent papers (title, abstract, year, link) are fetched from OpenAlex by a background job (once a minute it fetches up to five profiles that are due): right after a change, then weekly. Changing the ID drops the old papers. If OpenAlex is down the cache stays as it was and a retry follows after six hours; with no papers cached a supervisor is matched on their interests only. Only the supervisor's public ID goes to OpenAlex.
- A supervisor's score is how close their closest paper, or their interests, is to the topic (the same word-based `topic_matching.score_papers` that F9 uses, so F3's semantic search will improve both). Below 10% a supervisor is not suggested. The percentage is a prompt to look at their work, not a verdict.
- The coordinator also sees whose research is on file (interests, papers, fetch status) and can ask for everything to be fetched again.

### 11. Novelty alerts (F9)

- Every **7 days** a background job (it checks once a minute whether one is due) looks for papers published since the last check and compares them with the topic of every **watched group**: one with an accepted thesis (formed or active) and a proposal. The topic is the thesis title and abstract. Papers published before the proposal was first uploaded are never alerted: that is prior art, the originality check's (F3) job.
- Papers come from `paper_sources`: **OpenAlex** first, **arXiv** as the backup. Only a few keywords of the topic are sent, never the abstract. If both are down, that group is skipped, the check is recorded as partial or failed, and the next one searches the same window again (each check also looks 14 days back, since a service can list a paper days late). Nothing else in the app depends on these services.
- `topic_matching` scores each paper from 0 to 100 (TF-IDF similarity over words); at **30** or more it becomes an alert, at most five per group per check, closest first. A paper is never alerted twice for the same group. The percentage is a prompt to read the paper, not a verdict.
- The group's students, its supervisor and a joined co-supervisor see the alerts on **Novelty alerts**, each with its similarity, source, authors and a link. Students and supervisors **mark them read separately** (the supervisor and co-supervisor share one side); each new batch of papers sends them a bell notification. Everyone else gets 404.
- The coordinator sees only the **checks** (when, how many groups, papers and alerts, what could not be checked) and can queue one with **Run a check now**; they never see a topic or a paper.
- **F3 plug-in points:** `paper_sources.search_papers(query, since)` is the shared way to fetch published papers; `topic_matching.score_papers` is the one function that decides how close a paper is, so F3's semantic (embedding) search can replace its body without touching F9; `novelty_service.topic_of(thesis)` gives a group's topic text. Alerts store the paper's details themselves and reference nothing of F3's.

### 12. Supervisor requests, limits and the queue (F8)

- On **Thesis group**, a member of a ready group names up to **three supervisors in order**. The first is asked (it appears in their inbox with "you are their first choice" and a reply-by date). They accept, which forms the group, or decline.
- The group **moves on to its next choice** when the supervisor **declines**, does not answer within **3 days** (a background job checks every 5 minutes), is **full**, or has their account deleted. The group sees each choice and where it stands. Only the supervisor being asked sees the request.
- A supervisor is **full** when the groups they supervise (formed or active) reach their limit: their own, else the coordinator's default. A full supervisor is skipped, and when an acceptance fills someone up, every other group still asking them moves on at once. Accepting never goes past a limit. With no limit set, nobody is limited.
- When no choice is left, the group is **queued**: pending, with no supervisor. It can cancel and choose again, or wait for the coordinator.
- On **Supervisor allocation** the coordinator sets the default limit and a limit per supervisor, sees each supervisor's load, and **places** each queued group with a supervisor who has room; the group is formed at once, as if they had accepted. This is the one place the coordinator sees a group, and only its name, members and choices, never the thesis. Every step (requested, asked, declined, expired, skipped, accepted, queued, placed, cancelled) is kept in the **allocation log**.
- Supervisors see their own load and limit on **Theses**.

### 13. Expenses (F7)

- A thesis group logs its costs on **Expenses**: a category (GPU or cloud time, dataset, hardware, printing, other), what it was for, an amount in whole taka (BDT), the date (a Dhaka date, never in the future) and an optional receipt (PDF, PNG or JPG, up to 5 MB). Receipts are virus-scanned and PDFs are checked for scripts and attachments, like proposals, then kept on disk; the file type is read from the file's bytes, not from its name.
- Expenses belong to the **thesis**, so every member of the group shares them. Logging opens once the group is **registered for P1** (`active`) and closes, read-only, when the thesis is completed or archived.
- A member can edit or delete an expense **only while it is waiting**. The thesis's **supervisor** approves it, or rejects it with a reason; a decision is final. A joined co-supervisor can read the expenses but not decide them. Everyone else, and the coordinator, gets 404.
- The coordinator sets **one budget cap** (**Expense budget**) that applies to every group. Waiting and approved expenses count toward it; a rejected one frees its amount. The group is warned from 80% of the cap, and an expense that would pass the cap is refused. Lowering the cap never deletes expenses. With no cap set, nothing is limited. The coordinator sees no individual expenses.
- Each page shows a budget summary (approved, waiting, left, per category) and can **export a cost summary** as CSV.

### 14. Proposal review (F13)

- Everything happens on **Proposal review** (`/review`, the SRS `ReviewPage`); **Proposal** and **Theses** show each version's review status and link there. The page loads everything it shows from one call, `GET /api/proposals/review`; each write returns nothing and the page reloads it. The thesis's supervisor and joined co-supervisor open a comment on one **section** of the **latest** version. Each comment is a thread: the group's students and the reviewers reply under it. A reviewer can **resolve** a thread; a resolved thread takes no more replies.
- Only the **supervisor** decides: **approve**, **ask for changes** or **reject**, the last two with a note (up to 2000 characters, like comments). A decision is final: to change it, the group uploads a new version. A new upload starts `pending`; older versions keep their decision and threads, and can no longer be decided or get new threads (replies on open threads still work).
- The decision is a record for the group: it does not move phases or block uploads.
- Review is open only while the thesis is `active` (`review_open`); archived theses are read-only. Anyone who can't view the thesis gets 404, and so does a student who left the group.

### 15. Notifications and email (F14)

- Every role has a **bell** (sidebar on desktop, top bar on phones) with an unread count, the latest 30 alerts and **Mark all read**. Opening an alert marks it read and goes to its page. It polls `GET /api/notifications` every 30 s and on tab focus.
- Alerts are made in the same transaction as the change they report: a new proposal version, a review decision, a section comment or reply (to everyone on the thesis but the person who did it), a title change request (supervisor) and its decision (group), a deadline set or changed by the coordinator (students of the groups held to it), a logged expense (supervisor) and its decision (group), group invitations, declines and new members, a logged meeting (everyone on the thesis but the logger), an extension request (supervisor) and its decision (everyone on the thesis), and each supervisor-request step (request and withdrawal to the supervisor; confirmed or moved on to the group; a queued group to the coordinator), and account steps to the account owner (sign-up approved; deletion scheduled by the coordinator, approved, rejected or cancelled). A rejected sign-up has no account left to hold an alert, so only its email is queued, with the same retries, and its address is dropped once sent.
- **Reminders** go to groups that haven't submitted, 3 days and 1 day before their own due date (an extension counts). Each goes out once per due date: moving a deadline sends fresh ones.
- Each alert is also **emailed over SMTP**, unless the user turns off **Email me these too** in the bell. A background loop sends waiting emails every minute (codes first, ahead of any backlog of alerts), one SMTP login per server per round. Each email goes over the primary server, or the backup if the primary fails for any reason (down, login refused, Gmail's daily quota, rejected); each is sent under a row lock and marked sent right after, so it is never sent twice, and a failure is retried up to 5 times. Emails (plain text and HTML) carry the alert's title, its body and a link to its page at `APP_URL`. Bodies quote what users wrote, so every web address in them (links, bare domains, full-width or ideographic dots like `evil。com`, bare IPv4 addresses) is replaced by "[link removed, see ThesisFlow]": the only link is the app's own. A failing notification job never stops the others. A server that is down is skipped for the rest of the round; if every server is down, the round stops and no email loses a try. Direct emails to someone without an account (a sign-up's code, rejection or expiry) are sent as soon as they are queued, and dropped once sent or after their 5 tries; a code's email still unsent when the code stops working is dropped too, never sent late. A new code drops the unsent email of the code it replaces. **Fake mail:** an email to a `.test` address (reserved for testing, so no real inbox has one) never goes to the SMTP servers: with `FAKE_MAIL_HOST` set (docker-compose sets it to its `mailpit` service) it goes to that mail catcher, else it is dropped. Read it at http://localhost:8025. To set up email, run `scripts/setup-email.sh`: it walks you through the Gmail app password and the Brevo backup, writes `.env`, recreates the backend and sends a test email through each server. Without `SMTP_HOST` emails are only logged and dropped, so setting it up later sends no backlog; the bell still works.

### 16. Deadline extensions (F15)

- On **Deadline extensions** (`/extensions`) a group member asks for **1 to 14 more days** on the group's current phase deadline, with a reason. The group's **supervisor** approves or rejects it, with an optional note (up to 500 characters). That decision is **final**; the coordinator sees every request but doesn't take part.
- A request is refused (`409`, with the reason shown on the page) when the group isn't active, its deadline isn't set or isn't held to it, it is frozen, it already submitted, it already got an extension on this deadline, or it already has a request waiting. The same checks run again on approval.
- Approval sets the group milestone's `extended_due_at` at once and alerts everyone on the thesis; only that group's due date moves. Reminders and uploads follow the new date.
- **Start next semester** waits for a running extension (at most 14 days), and requests still waiting at rollover become `lapsed`.

## How it works

### Data model

| Table | What it holds |
|-------|---------------|
| `users` | Every account. Role (`student`, `faculty`, `coordinator`), email, ID number, name, faculty initials, Argon2 password hash, `approved`, `deletion_requested_at`, `deletion_approved_at`, `deletion_reason`. Students also have: current `thesis_id`, `phase` (P1/P2/P3, empty when completed), `phase_started_at`, `frozen_at`, `restart_requested_at`, `restart_approved`. |
| `theses` | A thesis group: `student_id`, `supervisor_id`, `co_supervisor_id`, `co_supervisor_accepted` (by them), `co_supervisor_approved` (by the supervisor), `status`, `deferrals`, `defer_pending`, `p1_registered`. `code` is the thesis ID shown to users: `T` + 8 random digits (unique), issued at P1 registration. |
| `proposals` | One per thesis, made on its first upload. |
| `proposal_versions` | One per upload: `version_no`, `phase`, title, abstract, original and stored file name, size, uploader, time, and the supervisor's review: `review_status` (`pending`, `approved`, `changes_requested`, `rejected`), `review_note`, `reviewed_at`. |
| `feedback_threads` | A review comment on one `section` of a version (`version_id`), and whether it is `resolved`. |
| `feedback_comments` | One message in a thread: the opening comment or a reply, with `author_id` (`SET NULL` on account deletion) and `body`. |
| `semesters` | One row per semester; the newest is the current one. Its `started_at` opens the one-week P1 registration. |
| `milestone_templates` | The deadline for each phase and semester (one row per phase and semester): due time, grace days, penalty per day. `theses.deadline_semester_id` says which semester's deadline a group works to (empty = the current one). |
| `group_milestones` | A thesis group's milestone for its phase in one semester: `submitted_at` and an optional `extended_due_at` (set by an approved extension, F15). |
| `extension_requests` | A group's request for more time (`thesis_id`, `semester_id`, `phase`, `days`, `reason`, requester), its `state` (`supervisor`, `approved`, `rejected`, `lapsed`), the supervisor's note, `decided_at` and `new_due_at`. At most one waiting per group. |
| `deliverables` | Links a group milestone to the version that counts: always the latest upload for that phase. |
| `expenses` | One cost of a thesis (`thesis_id`): category, description, `amount` (whole taka), `spent_on`, `status` (`pending`, `approved`, `rejected`), who submitted and decided it, the decision note, and the receipt (`receipt_name` as uploaded, `receipt_stored` on disk, `receipt_type`). |
| `budgets` | The coordinator's budget cap in whole taka. At most one row; it applies to every group. |
| `supervisor_requests` | A group's ordered supervisor choices (`thesis_id`, `supervisor_id`, `rank` 1 to 3, `state`: `waiting`, `asked`, `accepted`, `declined`, `expired`, `skipped`, `note` for why it was skipped, `asked_at`). The one `asked` is `theses.supervisor_id`; a pending thesis with no supervisor is in the queue. |
| `faculty_profiles` | A faculty member's own limit on supervised groups (`max_groups`; empty = the default applies), and their research for suggestions: `interests` (comma-separated tags), their `openalex_author` ID or ORCID iD, and the state of the last fetch of their papers (`sync_status`: `none`, `waiting`, `ok`, `failed`). |
| `faculty_papers` | A supervisor's paper copied from OpenAlex (title, abstract, year, link), so suggestions need no internet. At most 50 per supervisor; public data. |
| `supervision_settings` | The coordinator's default limit on groups per supervisor. At most one row; no row means no limit. |
| `allocation_events` | The allocation log: each step of a supervisor request, with the group name copied so it survives a cancel. |
| `novelty_runs` | One check for new papers: weekly or asked for by the coordinator (`status`: `queued`, `running`, `ok`, `partial`, `failed`), the window searched (`since`), and how many groups, papers and alerts it covered. The last `ok` run says where the next window starts. |
| `novelty_alerts` | A new paper close to a thesis group's topic (`thesis_id`, the paper's source, ID, title, authors, date, link and summary copied in, `similarity` 0 to 100). One per paper per thesis; read separately by students and supervisors. |

Thesis status: `pending` (waiting for the supervisor) → `formed` (accepted, not registered for P1: no thesis ID, no uploads) → `active` (registered for P1, has a thesis ID) → `completed` after P3, or `dropped` (archived after a restart or account deletion). All foreign keys to `users` are `SET NULL`, so deleting a user never deletes a thesis or a version.

### A student's path, step by step

1. Registers, enters the emailed code, and is logged in. Starts at **P1**.
2. On **Thesis group**, picks a supervisor, who accepts on **Theses** → thesis is `active`, gets `Txxxxxxxx`. Optionally adds a co-supervisor afterwards (both they and the supervisor accept).
3. In the first week of the semester, clicks **Register for P1**.
4. The coordinator sets the P1 deadline on **Deadlines**. The student uploads on **Proposal** before grace ends.
5. After every phase's grace has ended, the coordinator clicks **Start next semester**. The student moves to P2, then P3 the next semester, the same way (no registration needed for P2/P3).
6. After P3 the thesis is `completed`, unless the supervisor defers it.

If a deadline is missed, the account is frozen at the rollover; the student asks for a restart, and after approval the next rollover starts them at P1 with no group.

### What "Start next semester" does

It refuses (`409`) while any phase, or any group's extended deadline, is still open. Otherwise, for each approved student:

| Student's state | Result |
|-----------------|--------|
| Restart approved | Old thesis archived (`dropped`, or deleted if still `pending`), back to P1, unfrozen, no group. |
| Already frozen, or thesis completed | Nothing changes. |
| Missed their deadline | Frozen. |
| Nothing was due (no deadline, started late, P1 group not registered) | Same phase again. |
| Submitted P1 or P2 | Next phase. |
| Submitted P3, deferred | 1st deferral: P3 again (old upload no longer counts). 2nd: frozen. |
| Submitted P3, not deferred | Thesis `completed`, phase cleared. |

Then it lapses waiting extension requests, keeps all deadlines, clears the P1 registration of groups not still working to an open P1 deadline and adds a new semester row (which opens a new P1 registration week). The response gives counts: `advanced`, `completed`, `deferred`, `frozen`, `restarted`.

### Frontend behavior

- The session is the HttpOnly cookie from login; `api/client.js` adds the `X-ThesisFlow` header to every call. A `401` sends the user to `/login`.
- `Layout` loads `/api/auth/me` and shows only the tools in `user.tools`. The API refuses calls for tools a role doesn't have.
- The Deadlines page ticks its countdowns every second and reloads from the API every minute.
- All times are shown and entered in **Asia/Dhaka** time (UTC+6); the backend stores UTC. `PUT /api/milestones/{phase}` takes `due_local` (Dhaka wall-clock time, no zone) and refuses anything else; `GET /api/milestones` returns each deadline as Dhaka `due_date` and `due_time` for the form.
- Business rules live in the backend; the frontend only shows what the API returns (flags like `can_*`, statuses, choices). Display wording is computed there too: each deadline in `GET /api/milestones` carries `countdown_event` ("is due" / "grace time ends") and `submission_label` ("On time" or "N late days · −X%").
- Styling is Tailwind utility classes plus daisyUI components (`btn`, `badge`, `card`, `select`, `fieldset`); no hand-written CSS.
- Files are downloaded with `fetch` + a blob link, so a refused or missing file shows the backend's message.
- Delete actions ask for confirmation in a dialog first.

### Tests and CI

- `backend/tests/` has pytest tests for auth, accounts, theses, milestones and proposals (about 60 tests). They run against a separate `thesisflow_test` database (made by `db/init.sql`). Each test runs in a transaction that is rolled back, uploads go to a temp folder, and rate-limit counters are reset.
- `frontend/src/pages/*.test.jsx` has Vitest tests (SRS §8: forms and page states) for Login, Proposal, Deadlines and Proposal review, with the API mocked. Run `npm test` in `frontend/`.
- GitHub Actions (`.github/workflows/ci.yml`) runs on every PR and every push to `main`: backend tests on Python 3.12 with a pgvector Postgres 16 service (it first fails if Alembic has more than one migration head, e.g. two branches each added the next-numbered migration), and `npm test` plus `npm run build` for the frontend on Node 22.

### Migrations

`backend/alembic/versions/` holds the schema history, run in order on every backend start: users → proposals → milestones → user approval → proposal SHA-256 → deletion requests → ID numbers (8 digits) → faculty initials → grace days → theses and phases → restart approval → semesters → SRS milestone models (group milestones and deliverables) → random thesis IDs → session epoch → version delete requests → deletion reasons and the 7-day wait → wait starts at approval → supervisor and coordinator version deletes → co-supervisors added after a group forms → version deletes removed → thesis title and abstract with change requests → thesis expenses and the budget cap → proposal SHA-256 dropped (never read).

## Project layout (MVC)

```
backend/app/
  models/       Model: SQLAlchemy tables (User, Thesis, Proposal, ProposalVersion, Semester, MilestoneTemplate, GroupMilestone, Deliverable)
  services/     Model: business rules (auth, account, thesis, proposal, milestone, progress = phases + semester rollover)
  controllers/  Controller: FastAPI routers (check user, call a service, nothing else)
  schemas/      Pydantic request/response shapes
  deps.py       get_current_user, require_roles(...)
  rate_limit.py request limits (middleware)
  security.py   password hashing and JWTs
  passwords.py  password strength rules (sign-up and ADMIN_PASSWORD)
  virus_scan.py ClamAV scan of uploads
  uploads.py    upload folders, scan-or-refuse and the PDF safety check (proposals and receipts)
  config.py     settings from .env
  seed.py       dev test data
backend/alembic/versions/   DB migrations
backend/tests/              pytest
frontend/src/
  pages/        View: one file per page (RequestsPage = deletion + restart requests, AccountsPage = coordinator account list)
  components/   View: Layout (auth guard + sidebar nav, drawer on phones), ui.jsx (Icon/ICONS, Logo, PageHeader,
                Skeleton, Alerts, Avatar, Person, EmptyState)
  api/client.js fetch wrapper (sends the session cookie + `X-ThesisFlow` header)
  useAction.js  busy / error / success state for a page's API calls
  tools.jsx     nav + dashboard entry for each tool key the API returns in user.tools
  format.js     shared display formatting
docs/           SRS, class diagram (SVG + PNG), contribution tracker
```

**Rule: logic lives in the backend.** The frontend only shows what the API returns and sends what the user typed. Validation, permissions, status changes, calculations, filtering, sorting, and "can this user do X" checks all go in `services/`. If a page needs a derived value or a flag (e.g. `can_edit`), the API returns it. The frontend never decides it.

### API overview

| Method | Path | Who |
|--------|------|-----|
| GET | `/api/auth/signup-options` (roles, email domains, password rules, ID and code digit counts for the sign-up form) | anyone |
| POST | `/api/auth/register` | anyone |
| POST | `/api/auth/login` | anyone |
| POST | `/api/auth/logout` (ends all of this person's sessions) | logged in |
| GET | `/api/auth/me` | logged in |
| POST | `/api/auth/me/deletion-request` (`{reason, current_password}`) | student, faculty |
| GET | `/api/auth/accounts` (`?role=&id_prefix=` filters) | coordinator |
| POST | `/api/auth/accounts/{id}/deletion` (`{reason}`: deletes at once, emails the owner) | coordinator |
| GET / POST / DELETE | `/api/auth/deletion-requests[/{id}[/approve]]` (list, approve, reject or cancel) | coordinator |
| POST | `/api/auth/me/restart-request` | frozen student |
| GET / POST / DELETE | `/api/auth/restart-requests[/{id}[/approve]]` | coordinator |
| GET | `/api/milestones` | logged in |
| PUT | `/api/milestones/registration` | coordinator |
| PUT | `/api/milestones/{phase}` | coordinator |
| GET / POST / DELETE | `/api/theses/mine` (status with the faculty the student can pick, request a group, cancel a pending one) | student |
| POST / DELETE | `/api/theses/mine/co-supervisor` (`{co_supervisor_id}`: add one to a formed group; withdraw before they join) | student |
| POST | `/api/theses/mine/register` (register the group for P1, first week only) | student |
| GET | `/api/theses/requests` | faculty |
| POST | `/api/theses/requests/{id}/accept`, `/decline` | faculty |
| GET | `/api/theses` (with versions) | faculty: theses they supervise or co-supervise |
| PUT | `/api/theses/{id}/defer` | the thesis's supervisor |
| GET | `/api/novelty/mine`, `/api/novelty/thesis/{id}` (alerts, unread count, when it was last checked) | student (own); the thesis's supervisor and joined co-supervisor |
| POST | `/api/novelty/mine/read`, `/api/novelty/thesis/{id}/read` (mark all read for the caller's side) | student (own); the thesis's supervisor and joined co-supervisor |
| GET / POST | `/api/novelty/runs` (the last checks; queue a check now, one at a time) | coordinator |
| POST | `/api/recommendations/supervisors` (`{topic}`: supervisors with room, closest research first, with evidence) | student, coordinator |
| GET / PUT | `/api/recommendations/profile` (`{interests, openalex_author}`) | faculty |
| GET / POST | `/api/recommendations/research`, `/research/sync` (whose research is on file; fetch it all again) | coordinator |
| GET | `/api/proposals/mine` | student |
| POST | `/api/proposals/mine/versions` | student |
| POST | `/api/proposals/mine/title-change` (`{title, abstract}`) | student (own thesis) |
| POST / DELETE | `/api/proposals/title-changes/{id}[/approve]` (approve or reject within 3 days) | the thesis's supervisor |
| GET | `/api/proposals/versions/{id}/file` | student (own), the thesis's supervisor and joined co-supervisor |
| PUT | `/api/proposals/versions/{id}/review` (`{status, note}`: latest version only) | the thesis's supervisor |
| POST | `/api/proposals/versions/{id}/threads` (`{section, body}`: latest version only) | the thesis's supervisor and joined co-supervisor |
| POST | `/api/proposals/threads/{id}/comments` (`{body}`) | the thesis's students, supervisor and joined co-supervisor |
| POST | `/api/proposals/threads/{id}/resolve` | the thesis's supervisor and joined co-supervisor |
| GET | `/api/expenses/mine` (the group's expenses, budget summary and flags) | student |
| POST | `/api/expenses/mine` (form: `category`, `description`, `amount`, `spent_on`, optional `receipt` file) | student, own active thesis |
| PUT / DELETE | `/api/expenses/mine/{id}` (edit or delete while waiting; a new `receipt` replaces the old) | student, own thesis |
| GET | `/api/expenses/mine/export`, `/api/expenses/thesis/{id}/export` (CSV cost summary) | student (own), the thesis's supervisor and joined co-supervisor |
| GET | `/api/expenses/thesis/{id}` | the thesis's supervisor, joined co-supervisor, its students |
| POST | `/api/expenses/{id}/approve`, `/reject` (`{note}` required) | the thesis's supervisor |
| GET | `/api/expenses/{id}/receipt` | the thesis's students, supervisor and joined co-supervisor |
| GET / PUT / DELETE | `/api/expenses/budget` (`{cap}`) | coordinator |
| GET | `/api/extensions` (requests, and for students whether they can ask) | student (own group), faculty (groups they supervise), coordinator (all, read only) |
| POST | `/api/extensions` (`{days, reason}`) | student |
| POST | `/api/extensions/{id}/decision` (`{approve, note}`) | the group's supervisor |
| GET | `/api/notifications` (unread count, latest 30, email setting) | any signed-in user, own only |
| POST | `/api/notifications/{id}/read`, `/api/notifications/read` (all); both answer with the fresh inbox, same as `GET` | any signed-in user, own only |
| PUT | `/api/notifications/settings` (`{email_notifications}`) | any signed-in user |

Full request/response shapes are at http://localhost:5174/docs.

## Adding a feature

Example for proposals (F11):

1. `backend/app/models/proposal.py` — table. Import it in `models/__init__.py`.
2. `docker compose exec backend alembic revision --autogenerate -m "proposals"`, check the file, then `alembic upgrade head`.
3. `backend/app/schemas/proposal.py` — request/response models.
4. `backend/app/services/proposal_service.py` — the rules.
5. `backend/app/controllers/proposal_controller.py` — router with `prefix="/api/proposals"`. Add it in `main.py`.
6. `backend/tests/test_proposals.py`.
7. `frontend/src/pages/ProposalPage.jsx`, a route in `App.jsx`, and a tool entry in `tools.jsx` + `ROLE_TOOLS` in `models/user.py`.

Protect an endpoint by role:

```python
from app.deps import require_roles
from app.models.user import Role, User

@router.post("")
def create(user: User = Depends(require_roles(Role.coordinator)), db: Session = Depends(get_db)): ...
```

## Git workflow

- Branch off `main`: `feature/<short-name>` (e.g. `feature/proposal-upload`).
- Open a PR into `main`. CI runs backend tests and the frontend build.
- Two people adding migrations at once makes two Alembic heads. After pulling, if `alembic heads` shows more than one, set your migration's `down_revision` to the other head.
