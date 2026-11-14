"""Publish prebuilt JEE Main chapter packs into an explicit local development database."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from backend.app.api.routes.health import ALEMBIC_HEAD
from backend.app.api.routes.uploads import save_pack
from backend.app.config import Settings
from backend.app.db.models import QuestionPack, QuestionSet, StudentLibraryPublication
from backend.app.db.session import create_database_engine, create_session_factory
from backend.app.services.storage import make_storage
from shared.hashing import sha256_bytes
from shared.validator import validate_pack_bytes


def load(session, storage, root, *, report=None):
    paths = sorted(path for path in root.glob("jee-main-pi-*.json")
                   if path.name != "jee-main-pi-publication.json")
    if not paths:
        raise ValueError("No JEE Main chapter packs found")
    prepared = []
    refs = set()
    for path in paths:
        raw = path.read_bytes()
        pack = validate_pack_bytes(raw)
        if pack.schema_version != 2 or path.stem != pack.question_set.id:
            raise ValueError("Unexpected chapter pack identity")
        prepared.append((json.loads(raw), pack))
        for question in pack.question_set.questions:
            refs.update(ref for ref in (question.media_ref, question.solution_ref) if ref)
    if report:
        report(f"Uploading or verifying {len(refs)} figure files.")
    for index, ref in enumerate(sorted(refs), start=1):
        digest = Path(ref).stem
        key = f"figure-{digest}.png"
        raw = (root / key).read_bytes()
        if sha256_bytes(raw) != digest:
            raise ValueError("Offline figure integrity check failed")
        storage.put(key, raw)
        if report and (index % 100 == 0 or index == len(refs)):
            report(f"Figures ready: {index}/{len(refs)}")
    if report:
        report(f"Uploading pack files and preparing {len(prepared)} Library entries.")
    now = datetime.now(UTC)
    for index, (document, pack) in enumerate(prepared, start=1):
        meta = pack.question_set
        existing = session.get(QuestionSet, meta.id)
        if existing is None:
            row = save_pack(session, storage, document, now)
        else:
            row = session.scalar(select(QuestionPack).where(
                QuestionPack.set_id == meta.id, QuestionPack.version == meta.version,
            ))
            if existing.owner_account_id is not None or existing.archived:
                raise ValueError("Existing chapter conflicts with the prepared import")
            if row is None:
                latest = session.scalar(select(func.max(QuestionPack.version)).where(QuestionPack.set_id == meta.id))
                if latest is not None and latest >= meta.version:
                    raise ValueError("Prepared pack version must advance the existing chapter")
                row = save_pack(session, storage, document, now, existing=existing)
            elif not row.is_active or row.sha256 != pack.sha256:
                raise ValueError("Existing chapter conflicts with the prepared import")
        if row.sha256 != pack.sha256:
            raise ValueError("Chapter import changed validated bytes")
        publication = session.get(StudentLibraryPublication, row.id)
        if publication is None:
            session.add(StudentLibraryPublication(pack_id=row.id, enabled=True, updated_at=now))
        elif not publication.enabled:
            publication.enabled = True
            publication.updated_at = now
        if report and (index % 100 == 0 or index == len(prepared)):
            report(f"Library entries prepared: {index}/{len(prepared)}")
    session.commit()
    return len(prepared), sum(len(pack.question_set.questions) for _, pack in prepared), len(refs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    settings = Settings.from_environment()
    db = make_url(settings.database_url)
    if (settings.environment != "development" or settings.storage_backend != "local"
            or db.host not in {"localhost", "127.0.0.1"} or db.database != "assessment"):
        raise SystemExit("This command requires the local assessment database and local storage.")
    engine = create_database_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            if connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() != ALEMBIC_HEAD:
                raise SystemExit("Upgrade the local assessment database first.")
        with create_session_factory(engine)() as session:
            packs, questions, figures = load(session, make_storage(settings), args.source)
            print(f"Published {questions} questions in {packs} packs with {figures} offline figures.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
