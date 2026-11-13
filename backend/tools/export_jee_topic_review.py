"""Export an editable CSV for reviewing concepts in large JEE Main chapters.

The source bank is private. Keep the exported review CSV outside Git and
do not publish questions or solutions in the repository.
"""

import argparse
import csv
import json
from pathlib import Path

from backend.tools.prepare_jee_pi import MIN_JEE_YEAR, TOPIC_SPLIT_THRESHOLD, text_content


def export(source: Path, destination: Path):
    index = json.loads((source / "jee-main-index.json").read_bytes())
    if destination.exists():
        raise ValueError("Review CSV already exists; do not overwrite curator work")
    records = []
    for chapter in index["chapters"]:
        questions = json.loads((source / f"jee-main-{chapter['id']}.json").read_bytes())
        eligible = [question for question in questions
                    if isinstance(question.get("year"), int) and question["year"] >= MIN_JEE_YEAR]
        if len(eligible) <= TOPIC_SPLIT_THRESHOLD:
            continue
        for question in eligible:
            records.append({
                "chapter_id": chapter["id"], "chapter": chapter["title"],
                "subject": chapter["subject"], "question_id": question["id"],
                "year": question["year"],
                "suggested_source_topic": question.get("topic", question.get("concept", "")),
                "reviewed_topic": "",
                "preview": text_content(question["prompt"], [])[:180],
            })
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]) if records else [
            "chapter_id", "chapter", "subject", "question_id", "year",
            "suggested_source_topic", "reviewed_topic", "preview",
        ])
        writer.writeheader()
        writer.writerows(records)
    return len(records)


def approved_map(review_csv: Path, output: Path):
    if output.exists():
        raise ValueError("Topic map exists; refusing to overwrite")
    mapping = {}
    with review_csv.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            question_id = row["question_id"]
            topic = row["reviewed_topic"].strip()
            if not topic:
                raise ValueError(f"Missing reviewed topic for question {question_id}")
            if question_id in mapping and mapping[question_id] != topic:
                raise ValueError(f"Contradictory reviewed topic for {question_id}")
            mapping[question_id] = topic
    output.write_text(json.dumps(mapping, indent=2, ensure_ascii=False), encoding="utf-8")
    return len(mapping)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", type=Path, help="Private downloaded JEE chapter JSON directory")
    parser.add_argument("--csv", type=Path, required=True, help="Review CSV file")
    parser.add_argument("--to-map", type=Path,
                        help="Convert completed CSV to JSON topic map without overwriting")
    args = parser.parse_args()
    if args.to_map:
        count = approved_map(args.csv, args.to_map)
        print(f"Validated {count} reviewed question topics")
    else:
        if args.bank is None:
            parser.error("--bank is required when exporting a topic review CSV")
        count = export(args.bank, args.csv)
        print(f"Exported {count} questions from large chapters for manual concept review")


if __name__ == "__main__":
    main()
