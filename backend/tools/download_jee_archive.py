"""Download the existing private JEE archive from configured Supabase Storage.

Read-only against Supabase; the target directory must be new/empty. Run only
in a trusted backend operator environment with server-side storage credentials.
The resulting question files must remain outside Git.
"""

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from backend.app.config import Settings
from backend.app.services.storage import make_storage

CHAPTER_ID = re.compile(r"^[a-f0-9]{24}$")


def download(destination: Path, *, resume: bool = False):
    if not resume and destination.exists() and any(destination.iterdir()):
        raise ValueError("Destination must be empty to preserve any existing curated data")
    settings = Settings.from_environment()
    if settings.storage_backend != "supabase":
        raise ValueError("This command requires STORAGE_BACKEND=supabase")
    storage = make_storage(settings)
    def get(key):
        for attempt in range(3):
            try:
                return storage.get(key)
            except httpx.TransportError:
                if attempt == 2:
                    raise

    raw = get("jee-main-index.json")
    index = json.loads(raw)
    chapters = index.get("chapters", [])
    ids = [chapter["id"] for chapter in chapters]
    if not ids or any(not CHAPTER_ID.fullmatch(key) for key in ids) or len(set(ids)) != len(ids):
        raise ValueError("Invalid or duplicate source chapter identifiers")
    destination.mkdir(parents=True, exist_ok=True)
    index_file = destination / "jee-main-index.json"
    if resume and index_file.exists() and index_file.read_bytes() != raw:
        raise ValueError("The source index changed. Export to a fresh directory.")
    index_file.write_bytes(raw)

    def chapter_download(chapter_id):
        name = f"jee-main-{chapter_id}.json"
        path = destination / name
        if resume and path.exists():
            rows = json.loads(path.read_bytes())
            if isinstance(rows, list):
                return
        content = get(name)
        rows = json.loads(content)
        if not isinstance(rows, list):
            raise ValueError(f"Invalid source chapter: {name}")
        partial = path.with_suffix(".partial")
        partial.write_bytes(content)
        partial.replace(path)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(chapter_download, ids))
    return len(chapters)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--resume", action="store_true", help="Resume against the same source index")
    args = parser.parse_args()
    chapters = download(args.destination, resume=args.resume)
    print(f"Downloaded {chapters} private JEE chapters; never commit this folder.")


if __name__ == "__main__":
    main()
