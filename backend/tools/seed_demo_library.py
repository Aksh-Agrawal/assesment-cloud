"""Explicit idempotent demo loader. Never called by server startup."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from backend.app.api.routes.uploads import save_pack
from backend.app.config import Settings
from backend.app.db.models import QuestionSet, StudentLibraryPublication
from backend.app.db.session import create_database_engine, create_session_factory
from backend.app.services.storage import make_storage


def seed(session, storage, *, remove=False):
    for n in range(1, 5):
        set_id = f"demo-sample-{n}"
        row = session.get(QuestionSet, set_id)
        if remove:
            if row:
                row.archived = True
            continue
        if row:
            # Refuse to overwrite any unrelated content with matching identities.
            if row.owner_account_id is not None:
                raise ValueError("Demo identity collision")
            continue
        content = json.loads(
            (Path(__file__).resolve().parents[2] / "content" / f"sample_set_{n}.json").read_text(
                encoding="utf-8"
            )
        )
        pack = save_pack(session, storage, content, datetime.now(UTC))
        session.add(
            StudentLibraryPublication(pack_id=pack.id, enabled=True, updated_at=datetime.now(UTC))
        )
    session.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--remove", action="store_true", help="Archive demo sets without destroying history"
    )
    args = parser.parse_args()
    settings = Settings.from_environment()
    if settings.environment == "production":
        raise SystemExit("Demo loader is restricted to local/development environments")
    engine = create_database_engine(settings.database_url)
    with create_session_factory(engine)() as session:
        seed(session, make_storage(settings), remove=args.remove)
    engine.dispose()


if __name__ == "__main__":
    main()
