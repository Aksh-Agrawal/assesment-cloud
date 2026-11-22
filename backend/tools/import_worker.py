"""One leased import per worker. Run separately from HTTP; restart-safe queue polling."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import func, or_, select, text, update

from backend.app.config import Settings
from backend.app.db.models import ContentImportJob
from backend.app.db.session import create_database_engine, create_session_factory
from backend.app.services.document_import import ImportFailure
from backend.app.services.import_jobs import assets_for, cleanup_cancelled
from backend.app.services.storage import make_storage


def isolated_extract(name, data, mapping):
    with tempfile.TemporaryDirectory(prefix="questraa-import-") as temp:
        source, output = Path(temp) / "source.bin", Path(temp) / "result.json"
        source.write_bytes(data)
        try:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "backend.tools.import_extract",
                    str(source),
                    name,
                    json.dumps(mapping),
                    str(output),
                ],
                timeout=120,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
            )
            result = json.loads(output.read_text(encoding="utf-8"))
        except (OSError, ValueError, subprocess.SubprocessError):
            raise ImportFailure(
                "PROCESSING_TIMEOUT",
                "Processing failed or exceeded its time limit. Split the file or retry.",
            ) from None
        if "error_code" in result:
            raise ImportFailure(result["error_code"], result["error_message"])
        return result["result"]


@contextmanager
def worker_lock(factory):
    """Hold across extraction, including cancellation, to bound separate worker processes."""
    engine = factory.kw["bind"]
    if engine.dialect.name == "postgresql":
        with engine.connect() as connection:
            acquired = connection.scalar(text("SELECT pg_try_advisory_lock(724183091)"))
            try:
                yield acquired
            finally:
                if acquired:
                    connection.execute(text("SELECT pg_advisory_unlock(724183091)"))
    else:
        lock_name = "questraa-import-" + hashlib.sha256(str(engine.url).encode()).hexdigest() + ".lock"
        with (Path(tempfile.gettempdir()) / lock_name).open("a+b") as handle:
            handle.seek(0, 2)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            try:
                if sys.platform == "win32":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                yield False
                return
            try:
                yield True
            finally:
                handle.seek(0)
                if sys.platform == "win32":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle, fcntl.LOCK_UN)


def run_once(factory, storage, *, extractor=isolated_extract, clock=lambda: datetime.now(UTC)):
    with worker_lock(factory) as acquired:
        if not acquired:
            return False
        return _run_once(factory, storage, extractor=extractor, clock=clock)


def _run_once(factory, storage, *, extractor, clock):
    now, lease = clock(), uuid4().hex
    with factory() as session:
        # A single global lease bounds concurrent extraction, even if multiple workers start.
        busy = session.scalar(
            select(func.count())
            .select_from(ContentImportJob)
            .where(ContentImportJob.status == "processing", ContentImportJob.lease_until > now)
        )
        if busy:
            return False
        job = session.scalar(
            select(ContentImportJob)
            .where(
                or_(
                    ContentImportJob.status == "queued",
                    (ContentImportJob.status == "processing")
                    & (ContentImportJob.lease_until < now),
                )
            )
            .order_by(ContentImportJob.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return False
        # CAS also protects SQLite, where SELECT FOR UPDATE is unavailable.
        claimed = session.execute(
            update(ContentImportJob)
            .where(ContentImportJob.id == job.id, ContentImportJob.revision == job.revision)
            .values(
                status="processing",
                lease_token=lease,
                lease_until=now + timedelta(minutes=25),
                revision=job.revision + 1,
                updated_at=now,
            )
        )
        if not claimed.rowcount:
            session.rollback()
            return False
        session.commit()
        job_id = job.id
        assets = [
            (a.original_filename, a.storage_key, a.sha256, a.role) for a in assets_for(session, job)
        ]
        mapping = job.settings.get("mapping", {})
    start = time.monotonic()
    questions, warnings, extracted_text, headers = [], [], [], []
    metadata = {}
    failure = None
    key_results = []
    for name, key, sha, role in assets:
        try:
            data = storage.get(key)
            if hashlib.sha256(data).hexdigest() != sha:
                raise ImportFailure(
                    "SOURCE_INTEGRITY",
                    "The saved source file could not be verified. Upload it again.",
                )
            result = extractor(name, data, mapping)
            if role == "answer_key":
                key_results.append(result.get("text", ""))
                continue
            for q in result["questions"]:
                if any(prior["id"] == q["id"] for prior in questions):
                    q["id"] = "q-" + uuid4().hex
                q["position"] = len(questions) + 1
                questions.append(q)
            warnings.extend(result.get("warnings", []))
            extracted_text.append(result.get("text", ""))
            headers = result.get("headers", headers)
            metadata.update(result.get("metadata", {}))
            if len(questions) > 500:
                raise ImportFailure("QUESTION_LIMIT", "Use at most 500 questions per import.")
        except ImportFailure as error:
            failure = error
            warnings.append(f"{name}: {error.message}")
        except Exception:
            failure = ImportFailure(
                "STORAGE_UNAVAILABLE", "The saved source could not be read. Retry processing later."
            )
    if questions:
        from backend.app.services.library_catalog import SUBJECTS
        for field in ("subject", "chapter"):
            values = {q.get(field, "").strip() for q in questions if q.get(field, "").strip()}
            if len(values) == 1:
                value = next(iter(values))
                metadata.setdefault(field, SUBJECTS.get(value.lower(), value) if field == "subject" else value)
    if key_results:
        import re
        answer_map = {}
        for number, answer in re.findall(
            r"(?im)^\s*(\d+)\s*[.):\-\s]+\(?([A-Da-d]|[+-]?\d+(?:\.\d+)?)\)?\s*$",
            "\n".join(key_results),
        ):
            answer_map.setdefault(number, set()).add(answer.upper())
        for number, answers in answer_map.items():
            matched = [q for q in questions if q.get("source_number") == number]
            if len(matched) != 1:
                warnings.append(
                    f"Answer {number} could not be matched uniquely. Match it manually."
                )
            else:
                target = matched[0]
                if target["correct_key"]:
                    answers.add(target["correct_key"])
                if len(answers) != 1:
                    target["correct_key"] = ""
                    target["warnings"].append("Separate answer keys conflict. Verify manually.")
                else:
                    target["correct_key"] = next(iter(answers))
                    if target["question_type"] == "descriptive" and re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", target["correct_key"]):
                        target["question_type"] = "numeric"
    with factory() as session:
        job = session.get(ContentImportJob, job_id, with_for_update=True)
        if job.status != "processing" or job.lease_token != lease:
            return True  # Cancellation or a newer lease wins over stale worker results.
        if questions or not failure:
            draft = dict(job.draft)
            draft.update(
                questions=questions,
                source_text="\n\n".join(extracted_text)[:100_000],
                headers=headers,
            )
            draft["metadata"] = {**draft["metadata"], **metadata}
            job.draft = draft
        job.warnings = list(dict.fromkeys(warnings))
        job.status = "failed" if failure else "needs_review"
        job.error_code = failure.code if failure else None
        job.error_message = failure.message if failure else None
        job.lease_until, job.lease_token = None, None
        job.updated_at = clock()
        job.duration_ms = int((time.monotonic() - start) * 1000)
        job.revision += 1
        session.commit()
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--cleanup", action="store_true")
    args = parser.parse_args()
    settings = Settings.from_environment()
    engine = create_database_engine(settings.database_url)
    factory, storage = create_session_factory(engine), make_storage(settings)
    try:
        if args.cleanup:
            with factory() as session:
                print(
                    "Removed cancelled private sources:",
                    cleanup_cancelled(session, storage, datetime.now(UTC)),
                )
            return
        while True:
            worked = run_once(factory, storage)
            if args.once:
                return
            if not worked:
                time.sleep(2)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
