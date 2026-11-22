"""Convert a captured MARKS bank to versioned offline packs and PNG assets.

Run with Pillow installed. The source and figure cache stay outside Git.
"""

import argparse
import base64
import json
import math
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal, DecimalException
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from PIL import Image, ImageDraw, ImageOps

from backend.app.services.jee_learning import labels
from backend.app.services.jee_scope import ANNOTATIONS_KEY, EXCLUDED_QUESTION_IDS
from shared.validator import PackValidationError, validate_pack_bytes

MIN_JEE_YEAR = 2018
TOPIC_SPLIT_THRESHOLD = 20
DEFAULT_MAX_PACK_SIZE = 15
MAX_PACK_SIZE = 25
ARCHIVE_ID = re.compile(r"[a-f0-9]{24}")

HOSTS = {"cdn-question-pool.getmarks.app", "cdn.quizrr.in"}
VOID = {"img", "br", "hr", "meta", "col", "input", "wbr"}
BLOCK = {"p", "div", "li", "tr", "ul", "ol", "table", "blockquote"}
SYMBOLS = {
    "times": "×", "cdot": "·", "pm": "±", "leq": "≤", "geq": "≥", "neq": "≠",
    "infty": "∞", "rightarrow": "→", "leftrightarrow": "↔", "alpha": "α", "beta": "β",
    "gamma": "γ", "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π", "rho": "ρ",
    "sigma": "σ", "omega": "ω", "Delta": "Δ", "Omega": "Ω", "degree": "°",
}


@dataclass
class Element:
    tag: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)


class Markup(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.stack = [Element("")]
        self.feed(raw)
        self.close()

    def handle_starttag(self, tag, attrs):
        tag = tag.removeprefix("mml:").removeprefix("m:")
        element = Element(tag, dict(attrs))
        self.stack[-1].children.append(element)
        if tag not in VOID:
            self.stack.append(element)

    def handle_endtag(self, tag):
        tag = tag.removeprefix("mml:").removeprefix("m:")
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def text_content(raw, figures):
    def render(node):
        if isinstance(node, str):
            return node
        if node.tag in {"script", "style", "annotation", "annotation-xml"}:
            return ""
        if node.tag == "img":
            source = (node.attrs.get("src") or "").strip()
            if source not in figures:
                figures.append(source)
            return f" [Figure {figures.index(source) + 1}] "
        children = [render(child) for child in node.children]
        value = "".join(children)
        if node.tag == "br":
            return "\n"
        if node.tag in BLOCK:
            return "\n" + value + "\n"
        if node.tag in {"td", "th", "mtd"}:
            return " " + value + " | "
        if node.tag == "mtr":
            return "\n" + value + "\n"
        if node.tag in {"sup", "sub"}:
            return ("^(" if node.tag == "sup" else "_(") + value + ")"
        if node.tag in {"msup", "msub", "mfrac", "mroot", "mover", "munder"} and len(children) == 2:
            a, b = children
            return {
                "msup": f"{a}^({b})", "msub": f"{a}_({b})", "mfrac": f"({a})/({b})",
                "mroot": f"root({b}, {a})", "mover": f"{a}^({b})", "munder": f"{a}_({b})",
            }[node.tag]
        if node.tag == "msubsup" and len(children) == 3:
            return f"{children[0]}_({children[1]})^({children[2]})"
        if node.tag == "msqrt":
            return f"√({value})"
        if node.tag == "mfenced":
            return (node.attrs.get("open", "(") + node.attrs.get("separators", ",").join(children)
                    + node.attrs.get("close", ")"))
        return value

    def tex(match):
        expression = match[1] or match[2]
        expression = re.sub(r"\\([A-Za-z]+)\b", lambda m: SYMBOLS.get(m[1], m[0]), expression)
        return expression

    value = render(Markup(raw).stack[0])
    value = re.sub(r"\$\$([\s\S]*?)\$\$|\$([^$]+)\$", tex, value)
    return "\n".join(line for raw_line in value.splitlines() if (line := " ".join(raw_line.split())))


def figure_url_allowed(source):
    try:
        url = urlsplit(source)
        return (url.scheme == "https" and url.hostname in HOSTS
                and not url.username and not url.password and url.port is None)
    except ValueError:
        return False


def figure_bytes(source, cache):
    if source.startswith("data:image/"):
        return base64.b64decode(source.partition(",")[2], validate=True)
    if not figure_url_allowed(source):
        raise ValueError("Figure has an unsupported origin")
    return (cache / sha256(source.encode()).hexdigest()).read_bytes()


def cache_source_figures(archive, cache):
    sources = set()
    for _, rows in archive:
        for row in rows:
            if not isinstance(row, dict) or type(row.get("year")) is not int:
                continue
            if row["year"] < MIN_JEE_YEAR:
                continue
            fields = [row.get("prompt"), row.get("solution")]
            if isinstance(row.get("options"), list):
                fields.extend(opt.get("text") for opt in row["options"] if isinstance(opt, dict))
            for field_text in fields:
                if isinstance(field_text, str):
                    figures = []
                    text_content(field_text, figures)
                    sources.update(fig for fig in figures if figure_url_allowed(fig))

    cache.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=10) as client:
        def fetch(source):
            path = cache / sha256(source.encode()).hexdigest()
            if path.exists():
                return
            try:
                with client.stream("GET", source) as response:
                    response.raise_for_status()
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        data.extend(chunk)
                        if len(data) > 10_000_000:
                            return
                with Image.open(BytesIO(data)) as image:
                    if image.width * image.height > 36_000_000:
                        return
                    image.verify()
            except (httpx.HTTPError, OSError, ValueError, Image.DecompressionBombError):
                return  # The preparation pass records missing/corrupt assets by question.
            partial = path.with_suffix(".partial")
            partial.write_bytes(data)
            partial.replace(path)

        with ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(fetch, sorted(sources)))


def montage(sources, cache, output, missing):
    if not sources:
        return None
    panels = []
    unavailable = False
    for index, source in enumerate(sources, start=1):
        try:
            with Image.open(BytesIO(figure_bytes(source, cache))) as original:
                if original.width * original.height > 36_000_000:
                    raise ValueError("Figure dimensions exceed limits")
                original.thumbnail((730, 1000))
                background = Image.new("RGB", original.size, "white")
                transparent = original.convert("RGBA")
                background.paste(transparent, mask=transparent.getchannel("A"))
        except (OSError, ValueError, Image.DecompressionBombError):
            missing.add(sha256(source.encode()).hexdigest())
            unavailable = True
            continue
        panel = ImageOps.expand(background, border=(8, 22, 8, 8), fill="white")
        ImageDraw.Draw(panel).text((8, 4), f"Figure {index}", fill="black")
        panels.append(panel)
    if unavailable:
        return None
    result = Image.new("RGB", (max(p.width for p in panels), sum(p.height for p in panels)), "white")
    offset = 0
    for panel in panels:
        result.paste(panel, (0, offset))
        offset += panel.height
    if result.width * result.height > 3_900_000:
        result.thumbnail((750, 5200))
    stream = BytesIO()
    result.save(stream, format="PNG", optimize=True)
    if stream.tell() > 5_000_000:
        stream = BytesIO()
        result.quantize(colors=256).save(stream, format="PNG", optimize=True)
    raw = stream.getvalue()
    if len(raw) > 5_000_000:
        raise ValueError("Converted figure exceeds device size limit")
    digest = sha256(raw).hexdigest()
    (output / f"figure-{digest}.png").write_bytes(raw)
    return f"media/{digest}.png"


def balanced_batches(rows, max_pack_size):
    if rows:
        number = math.ceil(len(rows) / max_pack_size)
        base, extra = divmod(len(rows), number)
        start = 0
        for index in range(number):
            end = start + base + (index < extra)
            yield rows[start:end]
            start = end


def pack_groups(chapter, rows, topic_map, *, max_pack_size, chapter_practice=False):
    """Keep small chapters whole; group large chapters by supplied concept labels.

    Reviewed maps override source subtopic annotations. Provisional annotation
    status remains in the source sidecar; this function does not infer labels.
    """
    if chapter_practice or max_pack_size < len(rows) <= TOPIC_SPLIT_THRESHOLD:
        return [(f"Practice Set {index:02d}", batch) for index, batch in
                enumerate(balanced_batches(rows, max_pack_size), start=1)]
    if len(rows) <= TOPIC_SPLIT_THRESHOLD:
        return [(chapter["title"], rows)]

    topics = {}
    missing = []
    for row in rows:
        topic = topic_map.get(row["id"]) or row.get("subtopic") or row.get("topic") or row.get("concept")
        if (not isinstance(topic, str) or not topic.strip()
                or topic.strip().casefold() == chapter["title"].strip().casefold()):
            missing.append(row["id"])
            continue
        topics.setdefault(topic.strip(), []).append(row)
    if missing:
        raise ValueError(
            f"Chapter {chapter['title']!r} has {len(missing)} questions missing "
            f"reviewed concept labels; first IDs: {missing[:5]}"
        )

    batches = []
    for topic, questions in topics.items():
        batches.extend((topic, batch) for batch in balanced_batches(questions, max_pack_size))

    # Combine small adjacent concept groups when possible, retaining each
    # question's original topic; never mix topics across chapters.
    combined = []
    for label, questions in batches:
        if combined and len(combined[-1][1]) + len(questions) <= max_pack_size:
            previous_label, previous = combined[-1]
            labels = previous_label.split(" + ")
            if label not in labels:
                labels.append(label)
            combined[-1] = (" + ".join(labels), previous + questions)
        else:
            combined.append((label, list(questions)))
    return combined


def prepare(source, cache, output, *, only=None, version=1, topic_map=None,
            max_pack_size=DEFAULT_MAX_PACK_SIZE, chapter_practice=False, fetch_figures=False):
    if not 1 <= max_pack_size <= MAX_PACK_SIZE:
        raise ValueError(f"max_pack_size must be between 1 and {MAX_PACK_SIZE}")
    topic_map = topic_map or {}
    index_bytes = (source / "jee-main-index.json").read_bytes()
    manifest = json.loads(index_bytes)
    annotations_path = source / ANNOTATIONS_KEY
    annotation_map = json.loads(annotations_path.read_bytes()).get("questions", {}) if annotations_path.exists() else {}
    chapter_ids = [chapter["id"] for chapter in manifest["chapters"]]
    if not chapter_ids or len(set(chapter_ids)) != len(chapter_ids):
        raise ValueError("Archive index is empty or contains duplicate chapter identifiers")
    output.mkdir(parents=True, exist_ok=True)
    # Prevent stale outputs from older runs being published accidentally.
    if list(output.glob("jee-main-pi-*.json")):
        raise ValueError("Destination already contains JEE packs; prepare into an empty directory")
    missing_figures = set()
    total = 0
    generated = 0
    publication = []
    inventory = []
    quarantined = []
    seen = Counter()
    archive = []
    for chapter in manifest["chapters"]:
        if not ARCHIVE_ID.fullmatch(chapter["id"]):
            raise ValueError("Invalid archive chapter identifier")
        if only and chapter["id"] != only:
            continue
        source_rows = json.loads((source / f"jee-main-{chapter['id']}.json").read_bytes())
        if not isinstance(source_rows, list):
            raise ValueError(f"Invalid archive chapter: {chapter['id']}")
        source_rows = [row for row in source_rows
                       if not isinstance(row, dict) or row.get("id") not in EXCLUDED_QUESTION_IDS]
        labelled_rows = []
        for row in source_rows:
            if isinstance(row, dict) and row.get("id") in annotation_map:
                tag = labels(row, chapter, annotation_map[row["id"]])
                row = {**row, "subtopic": tag["topic"], "difficulty": tag["difficulty"],
                       "annotation_status": tag["status"]}
            labelled_rows.append(row)
        source_rows = labelled_rows
        archive.append((chapter, source_rows))
        seen.update(row["id"] for row in source_rows if isinstance(row, dict)
                    and isinstance(row.get("id"), str)
                    and type(row.get("year")) is int and row["year"] >= MIN_JEE_YEAR)
    if only and not archive:
        raise ValueError("Requested chapter is absent from the archive")
    if fetch_figures:
        cache_source_figures(archive, cache)
    for chapter, source_rows in archive:
        chapter_id = chapter["id"]
        counts = Counter()
        rows = []
        for index, row in enumerate(source_rows, start=1):
            question_id = row.get("id") if isinstance(row, dict) else None
            year = row.get("year") if isinstance(row, dict) else None
            if type(year) is int and year < MIN_JEE_YEAR:
                counts["historical"] += 1
                continue
            if type(year) is int:
                counts["eligible"] += 1
            else:
                counts["unknown_year"] += 1
            try:
                if type(year) is not int:
                    raise ValueError("unknown_year")
                if not isinstance(question_id, str) or not ARCHIVE_ID.fullmatch(question_id):
                    raise ValueError("invalid_question_id")
                if seen[question_id] != 1:
                    raise ValueError("duplicate_question_id")
                item, missing = prepare_question(row, chapter, topic_map, cache, output)
                if missing:
                    missing_figures.update(missing)
                    quarantined.append({"chapter_id": chapter_id, "row": index,
                                        "question_id": question_id, "reason": "missing_figure",
                                        "figure_hashes": sorted(missing)})
                    counts["quarantined"] += 1
                    continue
            except (DecimalException, KeyError, TypeError, ValueError, AttributeError) as error:
                # Store identifiers and error categories. Raw rows remain in the private archive.
                reason = (str(error) if type(error) is ValueError else type(error).__name__)
                quarantined.append({"chapter_id": chapter_id, "row": index,
                                    "question_id": question_id, "reason": reason})
                counts["quarantined"] += 1
                continue
            row = {**row, "prepared": item, "archive_row": index}
            rows.append(row)
        if rows:
            identity = "jee-main-pi-" + chapter_id
            title = chapter["title"]
            try:
                items = [{**row["prepared"], "position": position}
                         for position, row in enumerate(rows, start=1)]
                validate_pack_bytes(pack_bytes(chapter, identity, title, version, items))
            except PackValidationError:
                valid = []
                for row in rows:
                    try:
                        validate_pack_bytes(pack_bytes(chapter, identity, title, version,
                                                       [row["prepared"]]))
                    except PackValidationError as error:
                        issue = error.issues[0]
                        quarantined.append({"chapter_id": chapter_id, "row": row["archive_row"],
                                            "question_id": row["id"],
                                            "reason": f"{issue.code}: {issue.path}"})
                        counts["quarantined"] += 1
                    else:
                        valid.append(row)
                rows = valid
        counts["packable"] = len(rows)
        counts_by_year = Counter(row["year"] for row in source_rows
                                 if isinstance(row, dict) and type(row.get("year")) is int)
        inventory.append({
            "id": chapter_id, "subject": chapter["subject"], "title": chapter["title"],
            "source_questions": len(source_rows), "eligible": counts["eligible"],
            "unknown_year": counts["unknown_year"], "historical": counts["historical"],
            "packable": counts["packable"], "quarantined": counts["quarantined"],
            "year_counts": dict(sorted(counts_by_year.items())),
        })
        if not rows:
            continue
        groups = pack_groups(chapter, rows, topic_map, max_pack_size=max_pack_size,
                             chapter_practice=chapter_practice)
        for group_number, (label, group) in enumerate(groups, start=1):
            items = [{**row["prepared"], "position": position}
                     for position, row in enumerate(group, start=1)]

            # A group ID remains stable across repeated imports. Question IDs
            # stay unchanged to support review evidence and history.
            if chapter_practice:
                identity = f"jee-main-pi-{chapter_id}-practice-{group_number:03d}"
                suffix = f" - {label}"
                title = f"JEE Main - {chapter['title']}"[:200 - len(suffix)] + suffix
            elif len(groups) == 1:
                identity = "jee-main-pi-" + chapter["id"]
                title = "JEE Main – " + chapter["title"]
            else:
                identity = f"jee-main-pi-{chapter['id']}-{group_number:03d}"
                title = f"JEE Main – {chapter['title']} – {label}"[:200]
            raw = pack_bytes(chapter, identity, title, version, items)
            validate_pack_bytes(raw)
            (output / (identity + ".json")).write_bytes(raw)
            publication.append({
                "set_id": identity, "sha256": sha256(raw).hexdigest(),
                "question_count": len(items),
                "size_bytes": len(raw),
                "years": sorted({row["year"] for row in group}),
                "topic_labels": sorted({item["topic"] for item in items}),
            })
            total += len(items)
            generated += 1
            print(f"{chapter['title']} / {label}: {len(items)} questions", flush=True)

    (output / "jee-archive-inventory.json").write_text(json.dumps({
        "min_year": MIN_JEE_YEAR, "chapter_scope": only,
        "chapters": inventory, "quarantined": quarantined,
        "missing_figure_hashes": sorted(missing_figures),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    if only is None:
        (output / "jee-main-verified-counts.json").write_text(json.dumps({
            "source_chapters_sha256": sha256(json.dumps(
                manifest["chapters"], sort_keys=True, separators=(",", ":"),
            ).encode()).hexdigest(),
            "chapters": {item["id"]: item["year_counts"] for item in inventory
                         if not item["unknown_year"]},
        }, indent=2), encoding="utf-8")
    (output / "jee-main-pi-publication.json").write_text(json.dumps({
        "min_year": MIN_JEE_YEAR, "total_questions": total,
        "pack_count": generated, "packs": publication,
        "quarantined_rows": len(quarantined),
        "publication_ready": not quarantined,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    if quarantined:
        raise ValueError(f"{len(quarantined)} rows quarantined. See jee-archive-inventory.json. "
                         "The manifest is for review only.")
    print(f"Prepared {total} questions in {generated} packs (year >= {MIN_JEE_YEAR})")
    return total, len(missing_figures)


def pack_bytes(chapter, identity, title, version, items):
    return json.dumps({
        "schema_version": 2,
        "set": {
            "id": identity, "version": version, "title": title,
            "subject": "JEE Main " + chapter["subject"], "chapter": chapter["title"],
            "marking": {"correct": 4, "wrong": -1, "skip": 0},
        },
        "questions": items,
    }, ensure_ascii=False, allow_nan=False).encode()


def prepare_question(row, chapter, topic_map, cache, output):
    figures, solution_figures, missing = [], [], set()
    prompt = text_content(row["prompt"], figures)
    if not prompt or not isinstance(row["paper"], str) or not row["paper"].strip():
        raise ValueError("missing_prompt_or_paper")
    options = [{"key": opt["key"], "text": text_content(opt["text"], figures)}
               for opt in row["options"]]
    if row["kind"] == "numeric":
        answer = Decimal(row["answer"])
        if not answer.is_finite() or abs(answer.adjusted()) > 64:
            raise ValueError("invalid_numeric_answer")
        correct_key = format(answer, "f")
    elif row["kind"] == "choice":
        correct_key = row["answer"]
    else:
        raise ValueError("unsupported_question_kind")
    explanation = text_content(row["solution"], solution_figures)
    original_topic = topic_map.get(row["id"]) or row.get("subtopic") or row.get("topic") or row.get("concept")
    difficulty = row.get("difficulty", 3)
    if type(difficulty) is not int or not 1 <= difficulty <= 5:
        raise ValueError("invalid_difficulty")
    item = {
        "id": row["id"], "position": 1,
        "topic": original_topic.strip() if isinstance(original_topic, str)
        and original_topic.strip() else chapter["title"],
        "difficulty": difficulty, "question_text": f"{row['paper']}\n{prompt}",
        "options": options, "correct_key": correct_key,
        "media_ref": montage(figures, cache, output, missing),
    }
    if explanation:
        item["explanation"] = explanation
    if solution_figures:
        item["solution_ref"] = montage(solution_figures, cache, output, missing)
    return item, missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bank", type=Path)
    parser.add_argument("figure_cache", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--chapter")
    parser.add_argument("--version", type=int, default=1)
    parser.add_argument("--topic-map", type=Path, help="Reviewed JSON mapping question ID to concept")
    parser.add_argument("--max-pack-size", type=int, default=DEFAULT_MAX_PACK_SIZE)
    parser.add_argument("--chapter-practice", action="store_true",
                        help="Create balanced chapter practice sets without concept review")
    parser.add_argument("--fetch-figures", action="store_true",
                        help="Cache referenced figures from supported HTTPS sources for private review")
    args = parser.parse_args()
    mapping = json.loads(args.topic_map.read_text(encoding="utf-8")) if args.topic_map else {}
    if not isinstance(mapping, dict):
        raise ValueError("Topic mapping must be a JSON object keyed by question ID")
    total, missing = prepare(args.bank, args.figure_cache, args.destination, only=args.chapter,
                             version=args.version, topic_map=mapping,
                             max_pack_size=args.max_pack_size, chapter_practice=args.chapter_practice,
                             fetch_figures=args.fetch_figures)
    print(f"Prepared {total} questions. {missing} source figures unavailable.")


if __name__ == "__main__":
    main()
