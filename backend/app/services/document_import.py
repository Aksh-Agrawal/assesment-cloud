"""Bounded deterministic document extraction. No network access or inferred answers."""

import csv
import io
import json
import os
import posixpath
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from uuid import uuid4
from xml.etree import ElementTree as ET

import pymupdf
from PIL import Image

from backend.app.services.pdf_parser import parse_pdf_questions
from shared.validator import validate_pack_bytes

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 80
MAX_QUESTIONS = 500
MAX_TEXT = 2_000_000
MIMES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
    "json": "application/json",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
}


class ImportFailure(ValueError):
    def __init__(self, code, message):
        self.code, self.message = code, message
        super().__init__(message)


def safe_filename(name):
    if (
        not name
        or len(name) > 255
        or name != PureWindowsPath(name).name
        or name != PurePosixPath(name).name
        or any(ord(c) < 32 for c in name)
        or any(c in name for c in ':<>"|?*')
        or name.startswith(".")
    ):
        raise ImportFailure(
            "UNSAFE_FILENAME", "Choose a file with a simple filename, without folders."
        )
    return name


def safe_archive(data, required):
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        items = archive.infolist()
        if (
            len(items) > 2000
            or sum(i.file_size for i in items) > 40 * 1024 * 1024
            or len({i.filename for i in items}) != len(items)
        ):
            raise ValueError()
        for item in items:
            p = PurePosixPath(item.filename)
            if (
                p.is_absolute()
                or ".." in p.parts
                or "\\" in item.filename
                or ":" in item.filename
                or item.flag_bits & 1
                or item.file_size > 10 * 1024 * 1024
                or item.file_size > max(1, item.compress_size) * 200
                or (item.external_attr >> 16) & 0o170000 == 0o120000
            ):
                raise ValueError()
            if item.filename.lower().endswith(("vbaproject.bin", ".exe", ".dll")):
                raise ValueError()
        if required not in archive.namelist() or "[Content_Types].xml" not in archive.namelist():
            raise ValueError()
        return archive
    except (zipfile.BadZipFile, ValueError):
        raise ImportFailure(
            "CORRUPT_DOCUMENT", "This Office document is corrupt or exceeds safe archive limits."
        ) from None


def xml(data):
    # Reject DTD/entity declarations before stdlib XML parsing; bounded archive members.
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper() or b"\x00" in data:
        raise ImportFailure("UNSAFE_XML", "This document contains unsupported XML declarations.")
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        raise ImportFailure("CORRUPT_DOCUMENT", "This document contains unreadable XML.") from None


def validate_file(name, data):
    safe_filename(name)
    if not data:
        raise ImportFailure("EMPTY_FILE", "This file is empty.")
    if len(data) > MAX_BYTES:
        raise ImportFailure("FILE_TOO_LARGE", "Choose files totaling 20 MB or less.")
    fmt = name.rsplit(".", 1)[-1].lower()
    if fmt not in MIMES:
        raise ImportFailure(
            "UNSUPPORTED_FORMAT", "Use PDF, DOCX, PNG, JPEG, WEBP, CSV, XLSX or JSON."
        )
    if fmt == "pdf" and not data.startswith(b"%PDF-"):
        raise ImportFailure("CORRUPT_PDF", "This file is not a readable PDF.")
    if fmt in {"docx", "xlsx"}:
        with safe_archive(data, "word/document.xml" if fmt == "docx" else "xl/workbook.xml"):
            pass
    elif fmt in {"png", "jpg", "jpeg", "webp"}:
        try:
            with Image.open(io.BytesIO(data)) as img:
                expected = {"png": "PNG", "jpg": "JPEG", "jpeg": "JPEG", "webp": "WEBP"}[fmt]
                if (
                    img.format != expected
                    or img.width * img.height > 16_000_000
                    or getattr(img, "n_frames", 1) != 1
                ):
                    raise ValueError()
                img.verify()
        except Exception:
            raise ImportFailure(
                "CORRUPT_IMAGE", "Choose a valid still PNG, JPEG or WEBP image up to 16 megapixels."
            ) from None
    elif fmt in {"csv", "json"}:
        try:
            text = data.decode("utf-8-sig")
            if "\x00" in text:
                raise ValueError()
            if fmt == "json":
                validate_pack_bytes(data)
        except Exception:
            raise ImportFailure(
                "INVALID_TEXT", "Use UTF-8 CSV or a valid Questraa JSON question pack."
            ) from None
    return fmt, MIMES[fmt]


def ocr_image(data):
    executable = os.environ.get("QUESTRAA_TESSERACT")
    if not executable or not Path(executable).is_file():
        raise ImportFailure(
            "OCR_UNAVAILABLE",
            "Text recognition is unavailable. Upload a text PDF, DOCX or spreadsheet, or enter questions manually.",
        )
    with tempfile.TemporaryDirectory(prefix="questraa-ocr-") as directory:
        image_path = Path(directory) / "page.png"
        with Image.open(io.BytesIO(data)) as img:
            img.convert("RGB").save(image_path)
        try:
            result = subprocess.run(
                [executable, str(image_path), "stdout", "-l", "eng", "--psm", "3"],
                capture_output=True,
                timeout=20,
                check=True,
                env={**os.environ, "OMP_THREAD_LIMIT": "1"},
                shell=False,
            )
            return result.stdout.decode("utf-8", errors="replace")[:MAX_TEXT]
        except (OSError, subprocess.SubprocessError):
            raise ImportFailure(
                "OCR_FAILED",
                "Text recognition failed or timed out. Try a clearer image or correct questions manually.",
            ) from None


def candidate(text="", **values):
    return {
        "id": "q-" + uuid4().hex,
        "position": 1,
        "question_text": text,
        "question_type": "descriptive",
        "options": [],
        "correct_key": "",
        "explanation": "",
        "subject": "",
        "chapter": "",
        "topic": "",
        "difficulty": 1,
        "source_filename": "",
        "source_page": None,
        "source_number": "",
        "warnings": [],
        "reviewed": False,
        "media_ids": [],
        **values,
    }


def parse_text_pages(pages, filename):
    """Reuse the PDF MCQ detector; preserve every numbered non-MCQ as an ungraded candidate."""
    full = "\n\n".join(pages)
    if len(full) > MAX_TEXT:
        raise ImportFailure(
            "TEXT_LIMIT", "This document has too much text. Split it into smaller files."
        )
    # Feed original page text to the existing parser without font re-encoding losses.
    parsed = parse_pdf_questions(b"", filename, text_pages=pages)
    answer_start = re.search(r"(?im)^\s*(?:Answer\s+Key|Answers|Answer\s+Sheet)\s*[:\-]?\s*$", full)
    body = full[: answer_start.start()] if answer_start else full
    key_text = full[answer_start.end() :] if answer_start else ""
    keys = {}
    for number, answer in re.findall(
        r"(?im)^\s*(?:Q\s*)?(\d{1,4})\s*[.):\-\s]+\(?([A-Da-d]|[+-]?\d+(?:\.\d+)?)\)?\s*$", key_text
    ):
        keys.setdefault(number, []).append(answer.upper())
    matches = list(re.finditer(r"(?im)^\s*(?:Q(?:uestion)?\s*)?(\d{1,4})\s*[.):\-\]]\s+", body))
    detected = {}
    for q in parsed["candidate_questions"]:
        detected.setdefault(q["id"].removeprefix("q-"), []).append(q)
    result, seen = [], set()
    for idx, match in enumerate(matches):
        number = match.group(1)
        block = body[
            match.end() : matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        ].strip()
        original = (detected.get(number) or [None]).pop(0)
        page = 1
        offset = 0
        for pi, text in enumerate(pages):
            if match.start(1) < offset + len(text) + 2:
                page = pi + 1
                break
            offset += len(text) + 2
        q = candidate(block, source_filename=filename, source_page=page, source_number=number)
        if original:
            q.update(
                {k: original[k] for k in ("question_text", "options", "explanation")}
            )
            q["question_type"] = "mcq"
        else:
            inline = re.search(
                r"(?im)^\s*(?:Answer|Ans)\s*[:=]\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*$", block
            )
            if inline:
                q.update(
                    question_type="numeric",
                    correct_key=inline.group(1),
                    question_text=block[: inline.start()].strip(),
                )
            q["warnings"].append("Check question type and formatting against the original.")
        answers = set(keys.get(number, []))
        inline = re.search(
            r"(?im)^\s*(?:Answer|Ans|Correct Answer)\s*[:=]\s*\(?([A-Da-d])\)?\s*$", block
        )
        if inline:
            answers.add(inline.group(1).upper())
        if q["correct_key"]:
            answers.add(q["correct_key"])
        if len(answers) > 1:
            q["correct_key"] = ""
            q["warnings"].append("Conflicting answer keys. Confirm the answer from the source.")
        elif answers:
            q["correct_key"] = next(iter(answers))
            if q["question_type"] == "descriptive" and re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", q["correct_key"]):
                q["question_type"] = "numeric"
        if number in seen:
            q["correct_key"] = ""
            q["warnings"].append("Duplicate question number. Match the answer manually.")
            for prior in result:
                if prior["source_number"] == number:
                    prior["correct_key"] = ""
                    prior["warnings"].append(
                        "Duplicate question number. Match the answer manually."
                    )
        seen.add(number)
        if re.search(r"[∫∑√]|\\(?:frac|int)|diagram|figure", block, re.I):
            q["warnings"].append("Check mathematical notation or diagrams against the source.")
        result.append(q)
    if len(result) > MAX_QUESTIONS:
        raise ImportFailure(
            "QUESTION_LIMIT", "Split this document into at most 500 questions per import."
        )
    warnings = [f"Found {len(result)} candidates. Check the source for missed questions."]
    if not result:
        warnings.append(
            "No numbered questions found. Add questions manually or save the original as a learning resource."
        )
    unmatched = set(keys) - seen
    if unmatched:
        warnings.append(
            "Unmatched answer-key question numbers: " + ", ".join(sorted(unmatched))[:500]
        )
    return {"questions": result, "warnings": warnings, "text": full[:100_000]}


ALIASES = {
    "question_text": ["question", "question text", "prompt", "stem"],
    **{f"option_{k}": [f"option {k}", k, f"choice {k}"] for k in "abcd"},
    "correct_key": ["correct answer", "answer", "correct", "answer key"],
    "explanation": ["explanation", "solution"],
    "subject": ["subject"],
    "chapter": ["chapter"],
    "topic": ["topic"],
    "difficulty": ["difficulty"],
    "question_type": ["question type", "type"],
}


def spreadsheet(rows, filename, mapping=None):
    if not rows:
        return {"questions": [], "warnings": ["This spreadsheet is empty."], "headers": []}
    headers = [str(c).strip() for c in rows[0]]
    if len(headers) > 128 or any(len(row) > 128 for row in rows):
        raise ImportFailure("COLUMN_LIMIT", "Use at most 128 spreadsheet columns.")
    if len(headers) != len(set(headers)):
        raise ImportFailure(
            "DUPLICATE_COLUMNS", "Give each spreadsheet column a unique heading before importing."
        )

    def norm(s):
        return re.sub(r"[_\-\s]+", " ", s.lower()).strip()

    columns = {}
    for field, aliases in ALIASES.items():
        target = (mapping or {}).get(field)
        columns[field] = (
            next((i for i, h in enumerate(headers) if h == target), None)
            if target
            else next((i for i, h in enumerate(headers) if norm(h) in aliases), None)
        )
    questions = []
    for row_number, row in enumerate(rows[1:], 2):
        if not any(str(c).strip() for c in row):
            continue

        def value(field):
            i = columns.get(field)
            return str(row[i]).strip() if i is not None and i < len(row) else ""

        options = [{"key": k.upper(), "text": value("option_" + k)} for k in "abcd"]
        kind = value("question_type").lower() or "mcq"
        if kind not in {"mcq", "numeric", "descriptive"}:
            kind = "descriptive"
        difficulty = value("difficulty")
        q = candidate(
            value("question_text"),
            question_type=kind,
            options=options if kind == "mcq" else [],
            correct_key=value("correct_key").upper(),
            explanation=value("explanation"),
            subject=value("subject"),
            chapter=value("chapter"),
            topic=value("topic"),
            difficulty=int(difficulty) if difficulty in "12345" and len(difficulty) == 1 else 1,
            source_filename=filename,
            source_number=str(row_number - 1),
            source_page=row_number,
        )
        if not q["question_text"] or (kind == "mcq" and any(not o["text"] for o in options)):
            q["warnings"].append(
                f"Row {row_number}: missing question or options. Correct it or map columns again."
            )
        if not q["correct_key"]:
            q["warnings"].append(f"Row {row_number}: no answer provided.")
        questions.append(q)
    if len(questions) > MAX_QUESTIONS:
        raise ImportFailure("QUESTION_LIMIT", "Use at most 500 non-empty rows per import.")
    return {
        "questions": questions,
        "headers": headers,
        "warnings": [f"Imported {len(questions)} rows, including rows requiring correction."],
    }


def extract(name, data, mapping=None):
    fmt, _ = validate_file(name, data)
    warnings = []
    if fmt == "json":
        raw = json.loads(data)
        questions = [
            candidate(
                **{k: v for k, v in q.items() if k not in {"media_ref", "solution_ref"}},
                question_type="numeric" if not q["options"] else "mcq",
                source_filename=name,
            )
            for q in raw["questions"]
        ]
        for q, source in zip(questions, raw["questions"], strict=True):
            if source.get("media_ref") or source.get("solution_ref"):
                q["warnings"].append(
                    "Referenced pack media is not bundled. Keep as a resource or attach and verify media."
                )
                q["media_ids"] = ["missing-pack-media"]
        return {
            "questions": questions,
            "metadata": {k: raw["set"][k] for k in ("title", "subject", "chapter", "marking")},
            "warnings": [],
        }
    if fmt == "csv":
        try:
            return spreadsheet(
                list(csv.reader(io.StringIO(data.decode("utf-8-sig")))), name, mapping
            )
        except csv.Error:
            raise ImportFailure(
                "CORRUPT_CSV", "This CSV cannot be read. Use the sample template."
            ) from None
    if fmt in {"docx", "xlsx"}:
        required = "word/document.xml" if fmt == "docx" else "xl/workbook.xml"
        with safe_archive(data, required) as archive:
            if fmt == "xlsx":
                shared = []
                if "xl/sharedStrings.xml" in archive.namelist():
                    shared = [
                        "".join(x.itertext()) for x in xml(archive.read("xl/sharedStrings.xml"))
                    ]
                sheets = sorted(
                    n for n in archive.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)
                )
                if not sheets:
                    raise ImportFailure("EMPTY_SPREADSHEET", "No spreadsheet sheet was found.")
                first = next(
                    (el for el in xml(archive.read("xl/workbook.xml")).iter()
                     if el.tag.split("}")[-1] == "sheet"), None
                )
                if first is not None:
                    rid = first.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
                    rel_path = "xl/_rels/workbook.xml.rels"
                    relationships = xml(archive.read(rel_path)) if rel_path in archive.namelist() else []
                    relation = next((r for r in relationships if r.get("Id") == rid), None)
                    if relation is None or relation.get("TargetMode") == "External":
                        raise ImportFailure("CORRUPT_XLSX", "The first worksheet could not be read.")
                    target = relation.get("Target", "")
                    sheet = posixpath.normpath(target.lstrip("/") if target.startswith("/") else "xl/" + target)
                    if sheet not in sheets:
                        raise ImportFailure("CORRUPT_XLSX", "The first worksheet could not be read.")
                else:
                    sheet = sorted(sheets, key=lambda n: int(re.search(r"sheet(\d+)", n).group(1)))[0]
                rows = []
                root = xml(archive.read(sheet))
                for row in (el for el in root.iter() if el.tag.split("}")[-1] == "row"):
                    values = []
                    for cell in row:
                        ref = re.match(r"([A-Z]+)", cell.get("r", "A1"))
                        if ref is None:
                            raise ImportFailure("CORRUPT_XLSX", "This spreadsheet has invalid cell references.")
                        col = 0
                        for letter in ref.group(1):
                            col = col * 26 + ord(letter) - 64
                        if col > 128:
                            raise ImportFailure(
                                "COLUMN_LIMIT", "Use at most 128 spreadsheet columns."
                            )
                        while len(values) < col:
                            values.append("")
                        text = "".join(
                            el.text or ""
                            for el in cell.iter()
                            if el.tag.split("}")[-1] in {"v", "t"}
                        )
                        if cell.get("t") == "s":
                            try:
                                index = int(text)
                                if index < 0:
                                    raise ValueError()
                                text = shared[index]
                            except (ValueError, IndexError):
                                raise ImportFailure(
                                    "CORRUPT_XLSX", "This spreadsheet has invalid shared text."
                                ) from None
                        if any(el.tag.split("}")[-1] == "f" for el in cell):
                            text = ""  # Never execute formulas or trust stale cached answers.
                        values[col - 1] = text
                    rows.append(values)
                    if len(rows) > 501:
                        raise ImportFailure("QUESTION_LIMIT", "Use at most 500 question rows.")
                result = spreadsheet(rows, name, mapping)
                result["warnings"].append(
                    "Only the first sheet is imported. Formulas are left blank for correction."
                )
                return result
            root = xml(archive.read(required))
            paragraphs = []
            for el in root.iter():
                if el.tag.split("}")[-1] == "p":
                    text = "".join(x.text or "" for x in el.iter() if x.tag.split("}")[-1] == "t")
                    paragraphs.append(text)
            pages = ["\n".join(paragraphs)]
            warnings.append(
                "Word paragraphs and table cells are read in document order. Automatic numbering, equations and complex formatting need visual checking."
            )
            if any(n.startswith("word/media/") for n in archive.namelist()):
                warnings.append(
                    "Embedded images remain in the original DOCX. Save as a resource when a question depends on them."
                )
    elif fmt == "pdf":
        try:
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                if doc.needs_pass or not 0 < len(doc) <= MAX_PAGES:
                    raise ImportFailure("PAGE_LIMIT", "Use an unlocked PDF with 1–80 pages.")
                pages = []
                for page in doc:
                    text = page.get_text("text")
                    if len(re.sub(r"\s", "", text)) < 10:
                        if page.rect.width * page.rect.height * (120 / 72) ** 2 > 16_000_000:
                            raise ImportFailure(
                                "PAGE_SIZE_LIMIT",
                                "This scanned page is too large. Reduce its resolution before uploading.",
                            )
                        pix = page.get_pixmap(dpi=120)
                        text = ocr_image(pix.tobytes("png"))
                        warnings.append("OCR text needs checking against the original page.")
                    pages.append(text)
                    if page.get_images():
                        warnings.append(
                            "PDF contains images or diagrams. Check the original before publishing text-only questions."
                        )
        except ImportFailure:
            raise
        except Exception:
            raise ImportFailure(
                "CORRUPT_PDF", "This PDF cannot be read. Try exporting it again."
            ) from None
    else:
        pages = [ocr_image(data)]
        warnings.append("OCR text and diagrams need checking against the original photo.")
    result = parse_text_pages(pages, name)
    result["metadata"] = {"title": Path(name).stem[:200]}
    result["warnings"].extend(warnings)
    if any("image" in w or "diagram" in w for w in warnings):
        for q in result["questions"]:
            q["warnings"].append(
                "Verify any diagrams in the original. Text-only publication does not include source images."
            )
    return result
