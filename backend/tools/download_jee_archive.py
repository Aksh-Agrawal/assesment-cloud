"""Download the existing private JEE archive from configured Supabase Storage.

Read-only against Supabase; the target directory must be new/empty. Run only
in a trusted backend operator environment with server-side storage credentials.
The resulting question files must remain outside Git.
"""

import argparse
import json
import re
from pathlib import Path

from backend.app.config import Settings
from backend.app.services.storage import make_storage

CHAPTER_ID = re.compile(r"^[a-f0-9]{24}$")


def download(destination: Path):
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Destination must be empty to preserve any existing curated data")
    settings = Settings.from_environment()
    if settings.storage_backend != "supabase":
        raise ValueError("This command requires STORAGE_BACKEND=supabase")
    storage = make_storage(settings)
    raw = storage.get("jee-main-index.json")
    index = json.loads(raw)
    chapters = index.get("chapters", [])
    for chapter in chapters:
        if not CHAPTER_ID.fullmatch(chapter["id"]):
            raise ValueError("Invalid source chapter identifier")
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "jee-main-index.json").write_bytes(raw)
    for chapter in chapters:
        name = f"jee-main-{chapter['id']}.json"
        content = storage.get(name)
        rows = json.loads(content)
        if not isinstance(rows, list):
            raise ValueError(f"Invalid source chapter: {name}")
        (destination / name).write_bytes(content)
    return len(chapters)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    chapters = download(args.destination)
    print(f"Downloaded {chapters} private JEE chapters; never commit this folder.")


if __name__ == "__main__":
    main()
