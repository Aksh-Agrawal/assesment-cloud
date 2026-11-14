"""Review and optionally publish curated JEE Main offline packs to Supabase.

DRY RUN by default; production writes require explicit scope, consent and target
project confirmation. Run from a trusted operator workstation with authorized
backend DATABASE_URL and Supabase server credentials, never in the browser.
The original JEE archive is not deleted or modified.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from sqlalchemy.engine import make_url

from backend.app.api.routes.health import ALEMBIC_HEAD
from backend.app.config import Settings
from backend.app.db.session import create_database_engine, create_session_factory
from backend.app.services.storage import SupabaseStorageBackend
from backend.tools.publish_jee_pi import load
from shared.validator import validate_pack_bytes


def inspect(root: Path):
    manifest_path = root / "jee-main-pi-publication.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("min_year") != 2018:
        raise ValueError("Only JEE questions from 2018 onward are allowed")
    entries = manifest.get("packs", [])
    if not entries or not isinstance(entries, list):
        raise ValueError("No prepared JEE packs to publish")
    counts = 0
    refs = set()
    question_ids = set()
    set_ids = set()
    for entry in entries:
        set_id = entry["set_id"]
        if not set_id.startswith("jee-main-pi-"):
            raise ValueError("Unexpected prepared JEE pack ID")
        if set_id in set_ids:
            raise ValueError(f"Repeated pack in manifest: {set_id}")
        set_ids.add(set_id)
        raw = (root / (set_id + ".json")).read_bytes()
        if sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError(f"Manifest checksum differs for {set_id}")
        pack = validate_pack_bytes(raw)
        if pack.question_set.id != set_id or pack.schema_version != 2:
            raise ValueError(f"Invalid JEE pack identity/schema: {set_id}")
        if entry["question_count"] != len(pack.question_set.questions):
            raise ValueError(f"Question count mismatch: {set_id}")
        if not 1 <= entry["question_count"] <= 25:
            raise ValueError(f"Pack size must be 1–25 questions: {set_id}")
        if entry.get("size_bytes", len(raw)) != len(raw):
            raise ValueError(f"Download size mismatch: {set_id}")
        if not entry["years"] or min(entry["years"]) < 2018:
            raise ValueError(f"Pre-2018 or unproven JEE content: {set_id}")
        actual_topics = {question.topic for question in pack.question_set.questions}
        if actual_topics != set(entry["topic_labels"]):
            raise ValueError(f"Topic mapping mismatch: {set_id}")
        for question in pack.question_set.questions:
            if question.id in question_ids:
                raise ValueError(f"Repeated question across packs: {question.id}")
            question_ids.add(question.id)
            for ref in (question.media_ref, question.solution_ref):
                if ref:
                    refs.add(ref)
        counts += len(pack.question_set.questions)
    found = set(path.stem for path in root.glob("jee-main-pi-*.json")
                if path.name != "jee-main-pi-publication.json")
    expected = {entry["set_id"] for entry in entries}
    if found != expected:
        raise ValueError(f"Unexpected or missing files: {sorted(found ^ expected)}")
    for ref in refs:
        digest = Path(ref).stem
        if not ref.startswith("media/") or len(digest) != 64:
            raise ValueError("Unrecognized figure reference")
        raw = (root / f"figure-{digest}.png").read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"Damaged figure asset: {ref}")
    if counts != manifest.get("total_questions") or len(entries) != manifest.get("pack_count"):
        raise ValueError("Manifest total mismatch")
    approved = approved_exclusions(root, manifest)
    if question_ids & approved:
        raise ValueError("An approved exclusion is present in a release pack")
    return {"packs": len(entries), "questions": counts, "figures": len(refs)}


def approved_exclusions(root: Path, manifest: dict) -> set[str]:
    approval = manifest.get("quarantine_approval")
    if approval is None:
        return set()
    if not isinstance(approval, dict):
        raise ValueError("Invalid quarantine approval")
    ids = approval.get("question_ids")
    if (not isinstance(ids, list) or not ids
            or any(not isinstance(value, str) or not value for value in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Quarantine approval must list distinct question IDs")
    inventory_bytes = (root / "jee-archive-inventory.json").read_bytes()
    if sha256(inventory_bytes).hexdigest() != approval.get("inventory_sha256"):
        raise ValueError("Quarantine approval does not match the archive inventory")
    inventory = json.loads(inventory_bytes)
    rows = inventory["quarantined"]
    chapters = inventory["chapters"]
    if (inventory.get("chapter_scope") is not None or inventory.get("min_year") != 2018
            or not chapters or any(chapter["unknown_year"] for chapter in chapters)
            or len(ids) != len(rows) or len(ids) != manifest.get("quarantined_rows")
            or set(ids) != {row["question_id"] for row in rows}
            or any(row["reason"] != "missing_figure" for row in rows)
            or sum(chapter["quarantined"] for chapter in chapters) != len(ids)
            or sum(chapter["packable"] for chapter in chapters) != manifest["total_questions"]
            or sum(chapter["eligible"] for chapter in chapters)
            != manifest["total_questions"] + len(ids)):
        raise ValueError("Quarantine approval must cover every excluded missing-figure question")
    return set(ids)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prepared", type=Path, help="Validated output from prepare_jee_pi")
    parser.add_argument("--apply", action="store_true", help="Actually publish to production")
    parser.add_argument("--confirm-project-ref", help="Expected Supabase project ref")
    parser.add_argument("--rights-confirmed", action="store_true",
                        help="Operator confirms permission to redistribute these questions and figures")
    args = parser.parse_args()

    summary = inspect(args.prepared)
    manifest = json.loads((args.prepared / "jee-main-pi-publication.json").read_bytes())
    ready = (manifest.get("publication_ready") is not False
             and manifest.get("archive_complete") is not False
             and (not manifest.get("quarantined_rows", 0)
                  or bool(approved_exclusions(args.prepared, manifest))))
    print(f"Preflight passed: {summary}. Original JEE archive is unchanged.")
    if not args.apply:
        if not ready:
            print("Review only. Incomplete or quarantined archive rows block production publication.")
        print("Dry run only. No database or Supabase Storage changes.")
        return

    if not ready:
        raise SystemExit("Publishing blocked: finish preparation and resolve quarantined archive rows.")

    if not args.rights_confirmed:
        raise SystemExit("Publishing blocked: confirm rights to redistribute questions and figures.")
    settings = Settings.from_environment()
    project = urlsplit(settings.supabase_url).hostname
    if (settings.environment != "production" or settings.storage_backend != "supabase"
            or not args.confirm_project_ref or
            project != f"{args.confirm_project_ref}.supabase.co"):
        raise SystemExit("Production target mismatch; refusing publication.")
    url = make_url(settings.database_url)
    if url.host in {"localhost", "127.0.0.1"}:
        raise SystemExit("Production database URL must target the intended hosted database.")
    engine = create_database_engine(settings.database_url)
    try:
        with engine.connect() as conn:
            head = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
            if head != ALEMBIC_HEAD:
                raise SystemExit("Database migration is not current; refusing publication.")
        with (
            create_session_factory(engine)() as session,
            SupabaseStorageBackend(
                settings.supabase_url, settings.supabase_service_role_key,
                settings.supabase_storage_bucket,
            ) as storage,
        ):
            try:
                packs, questions, figures = load(
                    session, storage, args.prepared, report=lambda message: print(message, flush=True),
                )
            except httpx.TransportError as error:
                raise SystemExit(
                    f"Storage connection failed after retries ({type(error).__name__}). "
                    "Run the same release again once the connection is stable."
                ) from None
            if (packs, questions, figures) != (
                summary["packs"], summary["questions"], summary["figures"]
            ):
                raise ValueError("Publication result differs from verified manifest")
            print(f"Published {questions} questions as {packs} library packs; {figures} figures.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
