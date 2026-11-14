"""Seed one isolated student with 90 days of synthetic web practice."""

import argparse
import json
import os
import re
import secrets
import sys
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal
from random import Random
from uuid import UUID, uuid5

import httpx
from fastapi import HTTPException
from sqlalchemy import delete, or_, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from backend.app.api.routes.practice import Configuration, Save, configured_snapshot, new_draft
from backend.app.config import Settings
from backend.app.db.models import (
    Attempt,
    AttemptResponse,
    PracticeSession,
    QuestionPack,
    StudentAccount,
    StudentPasswordCredential,
    StudentSession,
    StudyProfile,
)
from backend.app.db.session import create_database_engine, create_session_factory
from backend.app.services.auth import password_hash
from backend.app.services.library import latest_packs
from backend.app.services.pairing import _aware
from backend.app.services.practice import (
    complete_practice,
    fingerprint,
    read_practice_pack,
    score_practice,
)
from backend.app.services.storage import make_storage
from backend.app.services.student_auth import PasswordAuthentication
from shared.models import answers_match, is_decimal_answer

NAMESPACE = UUID("8c374566-59d7-4237-898e-22686608c57a")
IST = timezone(timedelta(hours=5, minutes=30))
STUDENT_NAME = "Aarav Demo (Synthetic)"
PROFILE_NAME = "Analytics Demo (Synthetic)"
ATTEMPT_COUNT = 60
SUBJECTS = ("Physics", "Chemistry", "Mathematics", "Biology")
# Baseline skill by subject across the three months.
ABILITY = {
    "Physics": (0.43, 0.60, 0.79),
    "Chemistry": (0.79, 0.67, 0.46),
    "Mathematics": (0.48, 0.73, 0.60),
    "Biology": (0.66, 0.50, 0.76),
}


class SeedError(ValueError):
    """A safe operator-facing seeding error."""


@dataclass(frozen=True)
class Demo:
    seed: int

    @property
    def email(self):
        return f"analytics-demo-{self.seed}@questraa.example"

    @property
    def account_id(self):
        return uuid5(NAMESPACE, self.email)

    @property
    def profile_id(self):
        return uuid5(self.account_id, "study-profile")

    @property
    def attempt_ids(self):
        return [uuid5(self.profile_id, f"practice:{i}") for i in range(ATTEMPT_COUNT)]


def published_catalog(session):
    catalog = {subject: [] for subject in SUBJECTS}
    packs = session.scalars(latest_packs().order_by(QuestionPack.set_id))
    for pack in packs:
        subject = pack.subject.removeprefix("JEE Main ")
        if (subject in SUBJECTS[:3] and pack.set_id.startswith("jee-main-")
                and pack.question_count >= 16):
            catalog[subject].append(pack)
        if (subject == "Biology" and pack.question_count >= 8
                and (pack.set_id.startswith("iat-") or pack.title.casefold().startswith("iat "))):
            catalog[subject].append(pack)
    missing = [subject for subject, packs in catalog.items() if not packs]
    if missing:
        raise SeedError("Missing eligible published packs for " + ", ".join(missing))
    return catalog


def read_snapshot(storage, pack):
    try:
        snapshot = read_practice_pack(storage, pack)
    except (HTTPException, httpx.HTTPError):
        raise SeedError(f"Published pack unavailable or invalid: {pack.set_id} v{pack.version}") from None
    content = snapshot["set"]
    if (content["id"] != pack.set_id or content["version"] != pack.version
            or content["subject"] != pack.subject or content["chapter"] != pack.chapter
            or len(snapshot["questions"]) != pack.question_count):
        raise SeedError(f"Published metadata mismatch for {pack.set_id} v{pack.version}")
    return snapshot


def practice_slots(rng, as_of):
    first_day = as_of - timedelta(days=90)
    for month in range(3):
        subjects = list(SUBJECTS) * 5
        rng.shuffle(subjects)
        days = [0, *sorted(rng.sample(range(1, 29), 16)), 29]
        slots = sorted(days + rng.sample(days, 2))
        previous_day = None
        for day, subject in zip(slots, subjects, strict=True):
            if day == previous_day:
                hour = 20
            else:
                hour = 9 if slots.count(day) == 2 else rng.randint(17, 20)
            previous_day = day
            started = datetime.combine(
                first_day + timedelta(days=day + month * 30),
                time(hour, rng.randrange(60)),
                tzinfo=IST,
            )
            yield month, subject, started.astimezone(UTC)


def wrong_answer(rng, question):
    expected = question["correct_key"]
    if question["options"]:
        return rng.choice([opt["key"] for opt in question["options"] if opt["key"] != expected])
    number = Decimal(expected)
    candidates = [format(value, "f") for value in (-number, number + 1, number - 1, number / 10)]
    candidates += ["0", "1", "-1", "2"]
    return rng.choice([key for key in candidates
                       if is_decimal_answer(key) and not answers_match(expected, key)])


def generate_answer(rng, question, subject, skill):
    difficulty = question["difficulty"]
    chance = max(0.15, min(0.93, skill - 0.11 * (difficulty - 3)))
    skipped = rng.random() < 0.04 + (1 - chance) * 0.20
    confidence, selected = None, None
    if not skipped:
        correct = rng.random() < chance
        selected = question["correct_key"] if correct else wrong_answer(rng, question)
        confidence = rng.choices(
            ("sure", "not_sure", "guessing"),
            weights=(62, 32, 6) if correct else (16, 51, 33),
        )[0]
    base_seconds = {"Physics": 74, "Chemistry": 55, "Mathematics": 99, "Biology": 36}[subject]
    seconds = base_seconds * (0.65 + 0.16 * difficulty) * rng.lognormvariate(0, 0.40)
    if skipped:
        seconds *= rng.uniform(0.22, 0.75)
    elif confidence == "not_sure":
        seconds *= 1.22
    return {
        "question_id": question["id"],
        "selected_key": selected,
        "confidence": confidence,
        "marked_review": rng.random() < (0.31 if confidence in (None, "not_sure") else 0.06),
        "response_time_ms": round(max(4, min(seconds, 270)) * 1000),
    }


def build_practice(session, storage, demo, profile, as_of):
    rng = Random(demo.seed)
    catalog = published_catalog(session)
    for packs in catalog.values():
        rng.shuffle(packs)
    snapshots = {}
    occurrences = Counter()
    for attempt_id, (month, subject, started) in zip(
        demo.attempt_ids, practice_slots(rng, as_of), strict=True
    ):
        packs = catalog[subject]
        occurrence = occurrences[subject]
        # Revisit a familiar set twice across the three months.
        pack_index = 0 if occurrence in (6, 13) else occurrence
        pack = packs[pack_index % len(packs)]
        occurrences[subject] += 1
        if pack.id not in snapshots:
            snapshots[pack.id] = read_snapshot(storage, pack)
        low, high = (8, 14) if subject == "Biology" else (16, 21)
        config = Configuration(
            pack_version=pack.version,
            question_count=rng.randint(low, min(high, pack.question_count)),
            shuffle=True,
        )
        snapshot = configured_snapshot(snapshots[pack.id], config, attempt_id)
        row = new_draft(profile, pack, snapshot, attempt_id, started)
        skill = ABILITY[subject][month] + rng.uniform(-0.10, 0.10)
        save = Save(
            revision=0,
            mutation_id=uuid5(attempt_id, "confirm"),
            progress={
                "phase": "submit_confirm",
                "current_index": len(row.question_order) - 1,
                "responses": [
                    generate_answer(rng, question, subject, skill)
                    for question in snapshot["questions"]
                ],
            },
        )
        row.progress = save.progress.model_dump()
        row.last_save_id = save.mutation_id
        row.last_save_hash = fingerprint(save.model_dump(mode="json"))
        yield row


def existing_batch(session, demo, *, lock):
    query = select(StudentAccount).where(or_(
        StudentAccount.id == demo.account_id, StudentAccount.email == demo.email,
    ))
    account = session.scalar(query.with_for_update() if lock else query)
    profile = session.get(StudyProfile, demo.profile_id)
    if account is None and profile is None:
        if (session.scalar(select(PracticeSession.id).where(
                PracticeSession.id.in_(demo.attempt_ids)).limit(1))
                or session.scalar(select(Attempt.id).where(
                    Attempt.device_attempt_id.in_(demo.attempt_ids)).limit(1))):
            raise SeedError("Demo attempt identity collision")
        return None
    if (account is None or account.id != demo.account_id or account.email != demo.email
            or account.display_name != STUDENT_NAME or account.status != "active"
            or profile is None or profile.account_id != demo.account_id
            or profile.name != PROFILE_NAME or profile.exam_context != "IAT"
            or profile.status != "active"
            or session.get(StudentPasswordCredential, demo.account_id) is None):
        raise SeedError("Demo account or profile identity collision")
    drafts = session.scalars(select(PracticeSession).where(
        PracticeSession.id.in_(demo.attempt_ids),
    )).all()
    attempts = {
        row.device_attempt_id: row
        for row in session.scalars(select(Attempt).where(
            Attempt.device_attempt_id.in_(demo.attempt_ids),
        ))
    }
    if len(drafts) != ATTEMPT_COUNT or len(attempts) != ATTEMPT_COUNT:
        raise SeedError("Existing demo batch is incomplete")
    for draft in drafts:
        attempt = attempts[draft.id]
        if (draft.student_account_id != demo.account_id
                or draft.study_profile_id != demo.profile_id
                or draft.completed_attempt_id != attempt.id or draft.status != "completed"
                or draft.last_save_id != uuid5(draft.id, "confirm")
                or attempt.study_profile_id != demo.profile_id or attempt.source != "web"
                or attempt.ownership_state != "owned" or attempt.authenticated_device_id is not None
                or attempt.institute_assignment_id is not None
                or attempt.result_snapshot is None
                or attempt.payload_hash != fingerprint({
                    "content": draft.content_snapshot, "progress": draft.progress,
                })):
            raise SeedError("Existing attempts do not match the demo batch")
    return attempts


def remove_batch(session, demo, attempts):
    extra_profile = session.scalar(select(StudyProfile.id).where(
        StudyProfile.account_id == demo.account_id, StudyProfile.id != demo.profile_id,
    ).limit(1))
    extra_attempt = session.scalar(select(Attempt.id).where(
        Attempt.study_profile_id == demo.profile_id, Attempt.device_attempt_id.not_in(attempts),
    ).limit(1))
    extra_draft = session.scalar(select(PracticeSession.id).where(
        PracticeSession.student_account_id == demo.account_id, PracticeSession.id.not_in(attempts),
    ).limit(1))
    if extra_profile or extra_attempt or extra_draft:
        raise SeedError("Cleanup refused because the demo account has additional student activity")
    ids = [attempt.id for attempt in attempts.values()]
    response_count = sum(
        sum(attempt.result_snapshot[key] for key in ("correct", "wrong", "skipped"))
        for attempt in attempts.values()
    )
    deletions = (
        (delete(PracticeSession).where(PracticeSession.id.in_(attempts)), len(attempts)),
        (delete(AttemptResponse).where(AttemptResponse.attempt_id.in_(ids)), response_count),
        (delete(Attempt).where(Attempt.id.in_(ids)), len(attempts)),
        (delete(StudentPasswordCredential).where(
            StudentPasswordCredential.account_id == demo.account_id,
        ), 1),
        (delete(StudyProfile).where(StudyProfile.id == demo.profile_id), 1),
        (delete(StudentAccount).where(StudentAccount.id == demo.account_id), 1),
    )
    session.execute(delete(StudentSession).where(StudentSession.account_id == demo.account_id))
    for statement, expected in deletions:
        if session.execute(statement).rowcount != expected:
            raise SeedError("Cleanup could not delete the complete demo batch. Transaction rolled back.")


def rotate_password(session, demo, password):
    changed = session.execute(
        update(StudentPasswordCredential)
        .where(StudentPasswordCredential.account_id == demo.account_id)
        .values(password_hash=password_hash(password))
    )
    if changed.rowcount != 1:
        raise SeedError("The demo credential could not be updated. Transaction rolled back.")
    session.execute(delete(StudentSession).where(StudentSession.account_id == demo.account_id))


def complete_demo_practice(session, row):
    duration = sum(answer["response_time_ms"] for answer in row.progress["responses"])
    completed = row.started_at + timedelta(milliseconds=duration)
    attempt = complete_practice(session, row, 1, completed)
    shown = row.started_at
    for response in attempt.responses:
        response.first_shown_at = shown
        shown += timedelta(milliseconds=response.response_time_ms)
        if response.selected_key is not None:
            response.answered_at = shown
    return attempt


def report(demo, status, results=()):
    totals = Counter()
    subjects = Counter()
    dates = []
    for subject, started, result in results:
        subjects[subject.removeprefix("JEE Main ")] += 1
        dates.append(_aware(started).astimezone(IST).date().isoformat())
        for field in ("correct", "wrong", "skipped", "duration_ms"):
            totals[field] += result[field]
        totals["not_sure"] += result["confidence"]["not_sure"]["total"]
    return {
        "status": status,
        "email": demo.email,
        "student_account_id": str(demo.account_id),
        "study_profile_id": str(demo.profile_id),
        "assessments": len(dates),
        "responses": sum(totals[key] for key in ("correct", "wrong", "skipped")),
        "first_practice_day": min(dates, default=None),
        "last_practice_day": max(dates, default=None),
        "subjects": dict(sorted(subjects.items())),
        **totals,
    }


def run(session, demo, as_of, *, action, storage=None, password=None):
    """Operate inside one caller-owned transaction. Dry runs perform only reads."""
    attempts = existing_batch(session, demo, lock=action != "dry_run")
    if action == "remove":
        if attempts is None:
            return report(demo, "absent")
        remove_batch(session, demo, attempts)
        return report(demo, "removed")
    if action == "rotate_password":
        if attempts is None:
            raise SeedError("No matching demo batch found. Password rotation requires an existing batch.")
        rotate_password(session, demo, password())
        return report(demo, "password_rotated")
    if attempts is not None:
        subjects = dict(session.execute(select(
            PracticeSession.id, QuestionPack.subject,
        ).join(QuestionPack, QuestionPack.id == PracticeSession.pack_id).where(
            PracticeSession.id.in_(attempts),
        )).all())
        return report(demo, "already_seeded", (
            (subjects[row.device_attempt_id], row.started_at, row.result_snapshot)
            for row in attempts.values()
        ))

    profile = StudyProfile(
        id=demo.profile_id, account_id=demo.account_id, name=PROFILE_NAME,
        exam_context="IAT", status="active",
    )
    if storage is None:
        raise SeedError("Configure the application's published pack storage")
    rows = list(build_practice(session, storage, demo, profile, as_of))
    if action == "dry_run":
        return report(demo, "dry_run", (
            (row.content_snapshot["set"]["subject"], row.started_at, score_practice(row)[3])
            for row in rows
        ))

    account = StudentAccount(
        id=demo.account_id, email=demo.email, display_name=STUDENT_NAME,
        status="active", created_at=rows[0].started_at, updated_at=rows[0].started_at,
    )
    session.add(account)
    session.flush()
    PasswordAuthentication().enroll(session, account, password())
    profile.created_at = profile.updated_at = account.created_at
    session.add(profile)
    session.flush()
    completed = []
    for row in rows:
        session.add(row)
        completed.append(complete_demo_practice(session, row))
    return report(demo, "created", (
        (row.content_snapshot["set"]["subject"], row.started_at, attempt.result_snapshot)
        for row, attempt in zip(rows, completed, strict=True)
    ))


def database_target(settings, action, confirmation):
    url = make_url(settings.database_url)
    if url.get_backend_name() == "sqlite":
        if settings.environment == "production" or confirmation:
            raise SeedError("A production or project-confirmed run requires the project database")
        if (not url.database or url.query or url.host or url.database == ":memory:"
                or not os.path.isfile(url.database)):
            raise SeedError("Set DATABASE_URL to an existing local SQLite database")
        return "sqlite"
    if url.get_backend_name() not in ("postgres", "postgresql"):
        raise SeedError("Use local SQLite or a Supabase PostgreSQL project database")
    host = url.host or ""
    project = re.fullmatch(r"db\.([a-z0-9]{20})\.supabase\.co", host)
    if project:
        ref = project.group(1)
    elif re.fullmatch(r"aws-[a-z0-9-]+\.pooler\.supabase\.com", host):
        ref = (url.username or "").rpartition(".")[2]
    else:
        raise SeedError("Use the Supabase direct or pooler database URL")
    if (not re.fullmatch(r"[a-z0-9]{20}", ref) or url.database != "postgres"
            or set(url.query) - {"sslmode", "channel_binding"}
            or url.query.get("sslmode") not in ("require", "verify-ca", "verify-full")
            or any(os.environ.get(key) for key in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS"))):
        raise SeedError("Use an unambiguous project database URL with TLS required")
    if (confirmation is not None and confirmation != ref) or (action != "dry_run" and not confirmation):
        raise SeedError("Hosted writes require --confirm-project-ref matching the database URL")
    return ref


@contextmanager
def operation_transaction(factory, target, action, demo):
    with factory.begin() as session:
        configure_transaction(session, target, action, demo)
        if target == "sqlite" and action == "dry_run":
            # query_only belongs to the connection and survives transaction rollback.
            connection = session.connection()
            try:
                yield session
            finally:
                connection.exec_driver_sql("PRAGMA query_only=OFF")
        else:
            yield session


def configure_transaction(session, target, action, demo):
    if target == "sqlite":
        session.execute(text("PRAGMA foreign_keys=ON"))
        if action == "dry_run":
            session.execute(text("PRAGMA query_only=ON"))
        else:
            session.execute(text("BEGIN IMMEDIATE"))
    elif action == "dry_run":
        session.execute(text("SET TRANSACTION READ ONLY"))
        session.execute(text("SET LOCAL search_path TO public"))
    else:
        session.execute(text("SET LOCAL search_path TO public"))
        # Serialize seed/remove operations for the same identity before checking for rows.
        key = int.from_bytes(demo.account_id.bytes[:8], byteorder="big", signed=True)
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--dry-run", action="store_true", help="Preview without writes (default)")
    operation.add_argument("--apply", action="store_true", help="Create the complete demo batch")
    operation.add_argument("--remove", action="store_true", help="Remove the matching isolated batch")
    operation.add_argument(
        "--rotate-password", action="store_true", help="Replace the password and revoke demo sessions",
    )
    parser.add_argument("--seed", type=int, default=42, help="Stable demo identity and random seed")
    parser.add_argument("--as-of", type=date.fromisoformat, help="Exclusive end of the 90-day IST window")
    parser.add_argument("--confirm-project-ref", help="Required for hosted writes")
    args = parser.parse_args()
    today = datetime.now(IST).date()
    as_of = args.as_of or today
    if not 0 <= args.seed <= 2**31 - 1:
        parser.error("--seed must be between 0 and 2147483647")
    if not date(2000, 1, 1) <= as_of <= today:
        parser.error("--as-of must be between 2000-01-01 and today")
    action = "dry_run"
    if args.apply:
        action = "apply"
    elif args.remove:
        action = "remove"
    elif args.rotate_password:
        action = "rotate_password"
    demo = Demo(args.seed)
    console = None
    secret = None

    def new_password():
        nonlocal console, secret
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise SeedError("Run this operation from an interactive local terminal to receive the password")
        console = open("CONOUT$" if os.name == "nt" else "/dev/tty", "w", encoding="utf-8")
        secret = secrets.token_urlsafe(32)
        return secret

    try:
        settings = Settings.from_environment()
        target = database_target(settings, action, args.confirm_project_ref)
        storage = make_storage(settings) if action in ("apply", "dry_run") else None
        engine = create_database_engine(settings.database_url)
        try:
            with operation_transaction(create_session_factory(engine), target, action, demo) as session:
                result = run(session, demo, as_of, action=action,
                             storage=storage, password=new_password)
        finally:
            engine.dispose()
        if console is not None:
            console.write(f"Password for {demo.email}: {secret}\n")
            console.flush()
        print(json.dumps({"database_target": target, **result}, indent=2))
    except SeedError as exc:
        parser.exit(1, f"{exc}\n")
    except DBAPIError as exc:
        state = getattr(exc.orig, "sqlstate", None)
        if state == "42501" and action in ("remove", "rotate_password"):
            parser.exit(1, "The database role lacks permission for this operation. "
                        "Use an existing authorized operator database connection. "
                        "Transaction rolled back.\n")
        parser.exit(1, f"Demo database operation failed ({state or type(exc).__name__}). "
                    "Run --dry-run to check the batch state.\n")
    except (SQLAlchemyError, OSError, ValueError) as exc:
        parser.exit(1, f"Demo operation failed ({type(exc).__name__}). Check database configuration "
                       "and dependent records. If interrupted, rerun a dry run to check state.\n")
    finally:
        if console is not None:
            console.close()


if __name__ == "__main__":
    main()

