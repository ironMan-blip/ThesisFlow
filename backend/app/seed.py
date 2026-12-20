"""Fill a dev database with test data. Run: docker compose exec backend python -m app.seed

Dev only. Every seeded account uses the password in SEED_PASSWORD. The coordinator comes from ADMIN_NAME /
ADMIN_EMAIL / ADMIN_ID_NUMBER / ADMIN_PASSWORD. One transaction: it stops if the data is already there.

Every seeded account is fake: its email is on the reserved .test domain (schemas.user.TEST_EMAIL_DOMAINS), so no real
inbox gets its mail; with FAKE_MAIL_HOST set (docker-compose does) it lands in the fake inbox, Mailpit at
http://localhost:8025. Run again on a database seeded before this, it moves those accounts to the fake domains.

Seeds: 5 faculty; thesis groups in every state (pending, formed, active with uploads and meetings, co-supervised,
P2, frozen), with proposal review (a decided older version and open comment threads); a ready group with no thesis; a 2-member group inviting the demo student; loose students with
teammate-finder profiles; one deletion request, one restart request, one title change.
Also: supervisor limits with one full supervisor and a group in the placement queue (allocation log included); research
profiles with cached papers, so supervisor suggestions work offline; a budget cap with expenses in every state, one group
past the warning line; a finished novelty check with read and unread alerts; one granted deadline extension (F15).
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app import uploads
from app.config import settings
from app.database import SessionLocal
from app.models import (
    Budget, Expense, ExpenseCategory, ExpenseStatus, ExtensionRequest, ExtensionState, FacultyPaper, FacultyProfile, Meeting, MeetingTask,
    MilestoneTemplate, NoveltyAlert, NoveltyRun, Phase, Proposal, ProposalVersion, RunStatus, Semester,
    SupervisionSettings, Thesis, ThesisStatus, TitleChange, User,
)
from app.models.proposal import FeedbackComment, FeedbackThread, ProposalSection, ReviewStatus
from app.models.group import Group, GroupMember, Invitation, StudentProfile
from app.models.thesis import TITLE_CHANGE_WINDOW
from app.models.user import Role
from app.schemas.user import EMAIL_DOMAINS, TEST_EMAIL_DOMAINS
from app.security import hash_password
from app.services import auth_service, notification_service, progress_service, supervision_service

STUDENT_DOMAIN = TEST_EMAIL_DOMAINS[Role.student]


def _fake_old_seed(db) -> int:
    """Earlier seeds gave the accounts real-looking BRACU addresses, which real email now reaches: move them to the
    fake domains. Only seeded accounts (by their seeded IDs and real-domain addresses). Returns how many moved."""
    seeded = [f for _, f, _, _ in FACULTY] + [str(i) for i in range(10000001, 10000100)]
    moved = 0
    for u in db.scalars(select(User).where(User.id_number.in_(seeded))):
        local, _, domain = u.email.partition("@")
        if domain == EMAIL_DOMAINS.get(u.role):
            u.email = f"{local}@{TEST_EMAIL_DOMAINS[u.role]}"
            moved += 1
    db.commit()
    return moved

FACULTY = [
    ("faculty@bracu.test", "20000001", "Demo Faculty", "DF"),
    ("ahsan.habib@bracu.test", "20000002", "Ahsan Habib", "AH"),
    ("nusrat.jahan@bracu.test", "20000003", "Nusrat Jahan", "NJ"),
    ("tanvir.rahman@bracu.test", "20000004", "Tanvir Rahman", "TR"),
    ("farzana.akter@bracu.test", "20000005", "Farzana Akter", "FA"),
]

# (group name, state, supervisor, co-supervisor, versions, title, members). The first member leads and asked.
GROUPS = [
    ("Speech Lab", "pending", "AH", None, 0, None, ["Rafiul Islam", "Nabila Ahmed", "Fahim Rahman"]),
    ("Flood Watch", "formed", "NJ", None, 0, None, ["Tasnim Haque", "Rakib Hasan", "Sumaiya Akter"]),
    ("Fake News", "active", "DF", None, 2, "Detecting Fake News in Bangla Social Media",
     ["Sadia Karim", "Mahir Faisal", "Anika Tabassum"]),
    ("Edge Energy", "active", "NJ", "TR", 3, "Energy-Aware Scheduling for Edge Devices",
     ["Imran Hossain", "Tahmid Chowdhury", "Riya Das", "Shafin Alam"]),
    ("Land Chain", "active", "AH", "FA", 1, "Blockchain Land Registry Prototype",
     ["Mitu Chowdhury", "Sakib Khan", "Nusaiba Islam"]),
    ("Crop Vision", "p2", "DF", None, 1, "Crop Disease Detection with Lightweight CNNs",
     ["Arif Mahmud", "Farhan Kabir", "Jannat Ara"]),
    ("Dhaka Traffic", "frozen", "TR", None, 1, "Traffic Congestion Prediction in Dhaka",
     ["Lamia Sultana", "Omar Faruk", "Priya Saha"]),
    # After Dhaka Traffic: that group fills TR's limit of 1, so this request skips him and waits for the coordinator.
    ("Solar Map", "queued", "TR", None, 0, None, ["Nadia Rahman", "Zubair Ahmed", "Mahin Sarker"]),
    ("Health Bot", None, None, None, 0, None, ["Kamrul Hasan", "Sabrina Yasmin", "Rifat Ahmed"]),  # ready, no thesis
    ("Smart Grid", None, None, None, 0, None, ["Nafis Iqbal", "Tania Sultana"]),  # too small; invites Demo Student
]

# Research profiles (F10): (faculty, group limit or None, interests, [(paper title, year)]). FA has interests only.
RESEARCH = [
    ("DF", None, "machine learning,natural language processing,bangla nlp,computer vision",
     [("Bangla Fake News Detection with Transformer Models", 2024), ("Lightweight CNNs for Plant Disease Recognition", 2023)]),
    ("AH", None, "speech recognition,signal processing,blockchain",
     [("Low-Resource Bangla Speech Recognition", 2023), ("Smart Contracts for Public Land Records", 2022)]),
    ("NJ", 4, "edge computing,energy efficiency,internet of things,flood forecasting",
     [("Energy-Aware Task Scheduling on Edge Devices", 2024), ("IoT Sensor Networks for Flood Early Warning", 2022)]),
    ("TR", 1, "time series,traffic prediction,smart cities", [("Deep Learning for Urban Traffic Forecasting", 2023)]),
    ("FA", None, "security,blockchain,distributed systems", []),
]

# Loose students for the teammate finder: (name, interests, skills).
LOOSE = [
    ("Demo Student", "machine learning,nlp", "python,pytorch"),
    ("Ayesha Siddiqua", "computer vision,healthcare", "python,opencv"),
    ("Mehedi Hasan", "networks,iot", "c,arduino"),
    ("Ishrat Jahan", "web,hci", "react,figma"),
    ("Tanjim Rahman", "security,blockchain", "go,solidity"),
]


def _pdf(text: str) -> bytes:
    # Smallest valid one-page PDF; good enough for the viewer and the download endpoint.
    stream = f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out


def main():
    if not settings.seed_password:
        raise SystemExit("Set SEED_PASSWORD in .env")
    pw_hash = hash_password(settings.seed_password)  # hashed once: every account shares it
    now = datetime.now(timezone.utc)
    ids = iter(range(10000001, 10000100))
    written: list = []  # PDFs to remove if the commit fails

    with SessionLocal() as db:
        if auth_service.get_by_id_number(db, FACULTY[0][1]):
            raise SystemExit(f"Seed data already present; moved {_fake_old_seed(db)} seeded accounts to fake emails")

        def user(name, role=Role.student, email=None, id_number=None, **kw):
            email = email or f"{name.lower().replace(' ', '.')}@{STUDENT_DOMAIN}"
            u = User(email=email, id_number=id_number or str(next(ids)), full_name=name, password_hash=pw_hash,
                     role=role, email_verified_at=now, **kw)
            db.add(u)
            return u

        if progress_service.current_semester_id(db) is None:
            db.add(Semester(started_at=now - timedelta(days=2)))  # P1 registration still open
            db.flush()
        # A semester is ~16 weeks; every phase is due in the 2nd week of the next one, after its P1 registration week.
        semester = db.get(Semester, progress_service.current_semester_id(db))
        due = semester.started_at + timedelta(weeks=17, days=3)
        for phase in (Phase.P1, Phase.P2, Phase.P3):
            if db.get(MilestoneTemplate, (phase, semester.id)) is None:
                db.add(MilestoneTemplate(phase=phase, due_at=due, grace_days=3, penalty_per_day=5, semester_id=semester.id))

        fac = {ini: user(name, Role.faculty, email, idn, initials=ini) for email, idn, name, ini in FACULTY}
        db.flush()
        # Limits (F8) and research (F10). Papers are cached as if synced; with no OpenAlex ID the sync leaves them be.
        db.add(SupervisionSettings(default_limit=6))
        for ini, limit, interests, papers in RESEARCH:
            db.add(FacultyProfile(user_id=fac[ini].id, max_groups=limit, interests=interests, papers=[
                FacultyPaper(source_id=f"seed-{ini}-{i}", title=t, year=y, abstract=f"{t}: method, data and results.")
                for i, (t, y) in enumerate(papers)
            ]))
        theses = {}  # group name -> (thesis, members, group milestone), for the extras after the loop

        loose = {}
        for name, interests, skills in LOOSE:
            email = f"student@{STUDENT_DOMAIN}" if name == "Demo Student" else None
            loose[name] = user(name, email=email)
            db.flush()
            db.add(StudentProfile(user_id=loose[name].id, interests=interests, skills=skills,
                                  bio=f"Hi, I'm {name.split()[0]}. Looking for a thesis group."))
        loose["Tanjim Rahman"].deletion_requested_at = now - timedelta(hours=3)
        loose["Tanjim Rahman"].deletion_reason = "I am transferring to another university next semester."
        notification_service.deletion_requested(db, loose["Tanjim Rahman"])  # what the request endpoint would send

        for gname, state, sup, co, n_versions, title, names in GROUPS:
            members = [user(n) for n in names]
            group = Group(name=gname, leader=members[0], members=[GroupMember(user=m) for m in members])
            db.add(group)
            db.flush()
            if gname == "Smart Grid":
                db.add(Invitation(group=group, invitee=loose["Demo Student"], invited_by=members[0]))
                notification_service.notify(
                    db, [loose["Demo Student"]], "Group invitation", f"{members[0].full_name} invited you to join {gname}.", "/thesis"
                )
            if state is None:
                continue

            asking = state in ("pending", "queued")  # supervision_service.start below picks the supervisor
            thesis = Thesis(
                group=group, student=members[0], supervisor=None if asking else fac[sup],
                status=ThesisStatus.pending if asking else ThesisStatus.formed if state == "formed" else ThesisStatus.active,
                code=None if asking or state == "formed" else progress_service.new_code(db),
                p1_registered=not asking and state not in ("formed", "p2"),
                phase=Phase.P2 if state == "p2" else Phase.P1,
                # Backdated so seeded uploads (an hour ago and later) count toward this phase.
                phase_started_at=now - timedelta(days=2),
                frozen_at=now - timedelta(days=1) if state == "frozen" else None,
                title=title, abstract=title and f"Problem, method and expected results for {title.lower()}.",
            )
            if co:
                thesis.co_supervisor_id = fac[co].id
                thesis.co_supervisor_accepted = thesis.co_supervisor_approved = True
            db.add(thesis)
            for m in members:
                m.thesis = thesis
            db.flush()
            if asking:  # the real request flow: ranked choices, logged, the first with room asked and notified
                choices = [fac[sup], fac["FA"]] if state == "pending" else [fac[sup]]
                supervision_service.start(db, thesis, choices, members[0])
            if state == "frozen":
                members[1].restart_requested_at = now - timedelta(hours=5)
                notification_service.restart_requested(db, members[1])

            if n_versions:
                proposal = Proposal(thesis_id=thesis.id)
                db.add(proposal)
                db.flush()
                versions = []
                for v in range(1, n_versions + 1):
                    data = _pdf(f"{title} - draft {v}")
                    path = uploads.folder("proposals") / f"{uuid.uuid4().hex}.pdf"
                    path.write_bytes(data)
                    written.append(path)
                    versions.append(ProposalVersion(
                        proposal_id=proposal.id, version_no=v, phase=thesis.phase, title=title, abstract=thesis.abstract,
                        original_filename=f"proposal_v{v}.pdf", stored_filename=path.name, size_bytes=len(data),
                        uploaded_by_id=members[(v - 1) % len(members)].id,
                        created_at=now - timedelta(hours=n_versions - v + 1),
                    ))
                db.add_all(versions)
                db.flush()
                if n_versions >= 2:  # proposal review (F13): the older version was decided, the latest waits
                    old, latest = versions[-2], versions[-1]
                    old.review_status, old.reviewed_at = ReviewStatus.changes_requested, old.created_at + timedelta(minutes=20)
                    old.review_note = "Good start. Narrow the objectives and add a timeline before the next upload."
                    for version, section, resolved, talk in (
                        (old, ProposalSection.objectives, True,
                         [(fac[sup], "Four objectives is too many for one semester; keep two."), (members[0], "Done in the next draft.")]),
                        (latest, ProposalSection.methodology, False,
                         [(fac[sup], "Which dataset do you train on, and how is it split?"),
                          (members[1], "We use a public dataset with a 70/15/15 split; added in section 4.")]),
                    ):
                        db.add(FeedbackThread(version_id=version.id, section=section, resolved=resolved,
                                              comments=[FeedbackComment(author_id=a.id, body=b) for a, b in talk]))
                gm = progress_service.group_milestone(db, members[0], create=True)
                progress_service.sync_deliverable(db, gm, members[0])
                theses[gname] = (thesis, members, gm)

            if state in ("active", "p2"):
                minute = now.replace(second=0, microsecond=0)
                for days_ago, notes, tasks in (
                    (9, "Kick-off: agreed scope, datasets and weekly schedule.",
                     [("Collect related papers", True), ("Set up the shared repository", True)]),
                    (2, "Reviewed the first draft; method section needs more detail.",
                     [("Rewrite the method section", False), ("Add a baseline experiment", False)]),
                ):
                    db.add(Meeting(
                        thesis_id=thesis.id, held_at=minute - timedelta(days=days_ago), notes=notes,
                        co_supervisor_attended=bool(co), recorded_by_id=fac[sup].id,
                        tasks=[MeetingTask(description=d, done=done, due_at=None if done else now + timedelta(days=5))
                               for d, done in tasks],
                    ))
            if gname == "Fake News":
                db.add(TitleChange(thesis_id=thesis.id, title="Detecting Fake News in Bangla and English Social Media",
                                   abstract="Extends the study to English posts and cross-lingual transfer."))
                notification_service.notify(
                    db, [fac[sup]], "Title change requested",
                    f"{members[0].full_name} asked to change the title to: Detecting Fake News in Bangla and English Social Media. "
                    f"Decide within {TITLE_CHANGE_WINDOW.days} days.", "/theses",
                )

        # Budget (expenses): a cap; Fake News has one expense in each state, Edge Energy is past the 80% warning.
        db.add(Budget(cap=20_000))
        today = now.date()
        for gname, rows in (
            ("Fake News", [(ExpenseCategory.gpu_cloud, "Cloud GPU hours for model training", 4_500, 12, ExpenseStatus.approved, ""),
                           (ExpenseCategory.dataset, "Annotated Bangla news dataset licence", 2_500, 3, ExpenseStatus.pending, ""),
                           (ExpenseCategory.hardware, "New laptop", 9_000, 6, ExpenseStatus.rejected,
                            "Personal equipment is not covered; use the lab machines.")]),
            ("Edge Energy", [(ExpenseCategory.hardware, "Raspberry Pi cluster (4 boards)", 12_000, 20, ExpenseStatus.approved, ""),
                             (ExpenseCategory.printing, "Poster and report printing", 4_800, 4, ExpenseStatus.approved, "")]),
        ):
            thesis, members, _ = theses[gname]
            for i, (category, text, amount, days_ago, state, note) in enumerate(rows):
                decided = state != ExpenseStatus.pending
                db.add(Expense(
                    thesis_id=thesis.id, submitted_by_id=members[i % len(members)].id, category=category, description=text,
                    amount=amount, spent_on=today - timedelta(days=days_ago), status=state, decision_note=note,
                    decided_by_id=thesis.supervisor_id if decided else None,
                    decided_at=now - timedelta(days=days_ago - 1) if decided else None,
                ))

        # Novelty alerts: one finished weekly check; Fake News has an unread and a read alert, Crop Vision an unread one.
        run = NoveltyRun(trigger="weekly", status=RunStatus.ok, created_at=now - timedelta(days=1),
                         started_at=now - timedelta(days=1), finished_at=now - timedelta(days=1) + timedelta(minutes=2),
                         since=today - timedelta(days=8), theses_checked=len(theses), papers_seen=148, alerts_created=3)
        db.add(run)
        db.flush()
        for gname, title, similarity, seen in (
            ("Fake News", "Cross-lingual Fake News Detection for Low-Resource South Asian Languages", 62, False),
            ("Fake News", "A Survey of Misinformation Detection on Social Media", 38, True),
            ("Crop Vision", "MobileNet Variants for Leaf Disease Classification on Smartphones", 55, False),
        ):
            db.add(NoveltyAlert(
                thesis_id=theses[gname][0].id, run_id=run.id, source="openalex", source_id=f"seed-{title[:40]}", title=title,
                authors="A. Rahman, S. Chowdhury", published_on=today - timedelta(days=5),
                summary=f"{title}. Close to this group's topic; check it does not cover the same contribution.",
                similarity=similarity, created_at=run.finished_at,
                student_seen_at=run.finished_at if seen else None, supervisor_seen_at=run.finished_at if seen else None,
            ))

        # Deadline extension (F15): Land Chain was given a week past the P1 deadline.
        land, land_members, land_gm = theses["Land Chain"]
        land_gm.extended_due_at = due + timedelta(days=7)
        db.add(ExtensionRequest(
            thesis_id=land.id, semester_id=semester.id, phase=Phase.P1, requested_by_id=land_members[0].id, days=7,
            reason="Our field survey of land offices was delayed by a strike, so the data chapter needs another week.",
            state=ExtensionState.approved, supervisor_supports=True, supervisor_note="The delay was outside their control.",
            decided_at=now, new_due_at=land_gm.extended_due_at,
        ))

        try:
            db.commit()
        except Exception:
            for p in written:
                p.unlink(missing_ok=True)
            raise
    print(f"Seeded {len(FACULTY)} faculty, {len(GROUPS)} groups, {len(LOOSE) + 1} loose students. "
          f"Log in with ID 10000001 (student) or 20000001 (faculty) and SEED_PASSWORD.")


if __name__ == "__main__":
    main()
