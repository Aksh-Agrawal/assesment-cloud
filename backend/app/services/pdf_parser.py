"""Cloud PDF text extraction and multiple-choice question parsing using PyMuPDF."""

import re
from dataclasses import dataclass
from typing import Any

import pymupdf


class PdfParseError(ValueError):
    """Raised when PDF cannot be read or parsed."""


class ScannedPdfError(PdfParseError):
    """Raised when PDF lacks extractable text and OCR is not available."""


@dataclass
class CandidateQuestion:
    id: str
    position: int
    question_text: str
    options: list[dict[str, str]]
    correct_key: str
    explanation: str
    needs_answer: bool
    confidence: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "position": self.position,
            "question_text": self.question_text,
            "options": self.options,
            "correct_key": self.correct_key,
            "explanation": self.explanation,
            "needs_answer": self.needs_answer,
            "confidence": self.confidence,
        }


def _clean_text(text: str) -> str:
    lines = [line.strip() for line in text.splitlines()]
    cleaned = []
    for line in lines:
        if line:
            cleaned.append(line)
        elif cleaned and cleaned[-1] != "":
            cleaned.append("")
    return "\n".join(cleaned).strip()


def _is_scanned_pdf(doc: pymupdf.Document) -> bool:
    total_chars = 0
    total_words = 0
    for page in doc:
        text = page.get_text("text").strip()
        total_chars += len(re.sub(r"\s+", "", text))
        total_words += len(text.split())
    # If the entire PDF has less than 35 alphanumeric characters across all pages,
    # it is almost certainly scanned/raster images.
    return total_chars < 35 or total_words < 5


def _extract_answer_key_map(full_text: str) -> dict[int, str]:
    """Look for an Answer Key section at the end of the text."""
    key_map: dict[int, str] = {}
    match = re.search(
        r"(?:Answer\s+Key|Answers|Answer\s+Sheet|Solutions|Key)\s*[:\n\-]+(.*?)$",
        full_text,
        re.IGNORECASE | re.DOTALL,
    )
    if match:
        key_section = match.group(1)
        # Match patterns like: 1. A, 1-A, 1: A, 1.(A), (1) A, Q1 - A, 1 A
        pairs = re.findall(
            r"(?:Q(?:uestion)?)?\s*(\d{1,4})\s*[\.\:\-\)\s]+\(?([A-Da-d])\)?",
            key_section,
        )
        for num_str, opt in pairs:
            q_num = int(num_str)
            key_map[q_num] = opt.upper()
    return key_map


def _infer_subject(text: str) -> str:
    lower = text.lower()
    biology_words = ["cell", "mitochondria", "dna", "rna", "organism", "photosynthesis", "protein", "species", "plant", "animal", "tissue", "chromosome", "enzyme", "biology"]
    chemistry_words = ["molecule", "atom", "reaction", "acid", "base", "solution", "molar", "compound", "catalyst", "electron", "chemistry", "periodic", "valency"]
    math_words = ["math", "mathematics", "equation", "triangle", "integral", "derivative", "probability", "matrix", "algebra", "geometric", "calculate", "radius", "sum", "function", "polynomial", "solve"]
    physics_words = ["velocity", "force", "acceleration", "friction", "energy", "gravity", "mass", "circuit", "current", "voltage", "wave", "light", "optics", "physics"]

    bio_score = sum(lower.count(w) for w in biology_words)
    chem_score = sum(lower.count(w) for w in chemistry_words)
    math_score = sum(lower.count(w) for w in math_words)
    phys_score = sum(lower.count(w) for w in physics_words)

    scores = [
        (bio_score, "Biology"),
        (chem_score, "Chemistry"),
        (math_score, "Mathematics"),
        (phys_score, "Science"),
    ]
    scores.sort(key=lambda s: s[0], reverse=True)
    if scores[0][0] >= 1:
        return scores[0][1]
    return "General Practice"


def parse_pdf_questions(pdf_bytes: bytes, fallback_title: str = "Uploaded Assessment") -> dict[str, Any]:
    """Parse multiple-choice questions from PDF bytes using PyMuPDF.

    Returns dict containing:
      - candidate_questions: list[CandidateQuestion]
      - metadata: dict(title, subject, chapter, page_count)
      - warnings: list[str]
    """
    if not pdf_bytes:
        raise PdfParseError("Empty PDF file")

    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as err:
        raise PdfParseError(f"Could not open PDF file: {err}") from err

    if doc.page_count == 0:
        doc.close()
        raise PdfParseError("PDF contains no pages")

    if _is_scanned_pdf(doc):
        doc.close()
        # Per specification: Return clear message when OCR is unavailable
        raise ScannedPdfError(
            "This looks like a scanned PDF. OCR processing is not currently available."
        )

    # Extract text block by block preserving page flow
    raw_pages = []
    for page_idx in range(doc.page_count):
        page = doc[page_idx]
        text = page.get_text("text")
        raw_pages.append(text)
    doc.close()

    full_text = "\n\n".join(raw_pages)
    answer_key_map = _extract_answer_key_map(full_text)

    # Remove the Answer Key section from question text scanning to avoid false positives
    text_for_questions = re.sub(
        r"(?:Answer\s+Key|Answers|Answer\s+Sheet|Solutions|Key)\s*[:\n\-]+.*?$",
        "",
        full_text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    # Detect individual questions:
    # Look for question delimiters like:
    # "\n1. ", "\nQ1. ", "\nQuestion 1: ", "\n1) ", "\n[1] "
    question_pattern = re.compile(
        r"(?:^|\n)\s*(?:Q(?:uestion)?\s*)?(\d{1,4})\s*[\.\:\-\)\]]\s+",
        re.IGNORECASE,
    )

    matches = list(question_pattern.finditer(text_for_questions))
    candidates: list[CandidateQuestion] = []
    warnings: list[str] = []

    def parse_single_question_block(num: int, block_text: str) -> CandidateQuestion | None:
        block_text = block_text.strip()
        if not block_text:
            return None

        # Look for options A, B, C, D
        # Common formats: (A), A., A), [A], (a)
        # We search for markers: A, B, C, D in order
        opt_pattern = re.compile(
            r"(?:^|\n|\s{2,}|\t)\s*(?:[\(\[]\s*([A-Da-d])\s*[\)\]]|([A-Da-d])\s*[\.\:\-\)])\s+",
        )
        opt_matches = list(opt_pattern.finditer(block_text))
        if len(opt_matches) < 4:
            return None

        # Take first 4 matches that correspond to A, B, C, D
        # Filter for keys A, B, C, D in progression
        matched_opts = []
        expected_keys = ["A", "B", "C", "D"]
        exp_idx = 0
        for m in opt_matches:
            key = (m.group(1) or m.group(2)).upper()
            if exp_idx < 4 and key == expected_keys[exp_idx]:
                matched_opts.append((key, m))
                exp_idx += 1

        if len(matched_opts) != 4:
            return None

        q_start = 0
        first_opt_start = matched_opts[0][1].start()
        q_text = block_text[q_start:first_opt_start].strip()

        # Clean prompt
        q_text = re.sub(r"^(?:Q(?:uestion)?\s*)?\d{1,4}\s*[\.\:\-\)\]]\s*", "", q_text, flags=re.IGNORECASE).strip()
        if not q_text:
            return None

        # Extract text for options A, B, C, D
        options_dict = {}
        for i in range(4):
            key, m = matched_opts[i]
            val_start = m.end()
            if i < 3:
                val_end = matched_opts[i + 1][1].start()
            else:
                # End of block or start of explanation/answer
                ans_match = re.search(
                    r"(?:\n|\s{2,}|\t)\s*(?:Ans(?:wer)?|Correct\s*Answer|Solution|Explanation)\s*[:\-\.]+",
                    block_text[val_start:],
                    re.IGNORECASE,
                )
                if ans_match:
                    val_end = val_start + ans_match.start()
                else:
                    val_end = len(block_text)
            opt_text = block_text[val_start:val_end].strip()
            # Clean option text
            opt_text = re.sub(r"\s+", " ", opt_text)
            options_dict[key] = opt_text

        # Validate that all 4 options have non-empty text
        if any(not text.strip() for text in options_dict.values()):
            return None

        # Check inline answer / explanation
        correct_key = answer_key_map.get(num, "")
        explanation = ""
        tail = block_text[matched_opts[3][1].end():]

        inline_ans = re.search(
            r"(?:Ans(?:wer)?|Correct\s*Answer)\s*[:\-\.]*\s*\(?([A-Da-d])\)?",
            tail,
            re.IGNORECASE,
        )
        if inline_ans and not correct_key:
            correct_key = inline_ans.group(1).upper()

        inline_exp = re.search(
            r"(?:Explanation|Solution|Reason)\s*[:\-\.]+\s*(.*?)(?=$)",
            tail,
            re.IGNORECASE | re.DOTALL,
        )
        if inline_exp:
            explanation = inline_exp.group(1).strip()

        needs_answer = correct_key not in ("A", "B", "C", "D")
        confidence = "high" if not needs_answer else "needs_answer"

        return CandidateQuestion(
            id=f"q-{num}",
            position=len(candidates) + 1,
            question_text=q_text,
            options=[{"key": k, "text": options_dict[k]} for k in ("A", "B", "C", "D")],
            correct_key=correct_key if not needs_answer else "",
            explanation=explanation,
            needs_answer=needs_answer,
            confidence=confidence,
        )

    for idx, match in enumerate(matches):
        q_num = int(match.group(1))
        start_pos = match.start()
        end_pos = matches[idx + 1].start() if idx + 1 < len(matches) else len(text_for_questions)
        block = text_for_questions[start_pos:end_pos]
        cand = parse_single_question_block(q_num, block)
        if cand:
            # Reassign consecutive position
            cand.position = len(candidates) + 1
            candidates.append(cand)

    if not candidates:
        warnings.append("No multiple-choice questions with 4 options (A-D) could be reliably detected.")

    inferred_subject = _infer_subject(full_text)

    # Clean title
    title = fallback_title.replace(".pdf", "").replace("-", " ").replace("_", " ").title()
    if len(title) > 80:
        title = title[:80] + "..."

    return {
        "candidate_questions": [c.to_dict() for c in candidates],
        "metadata": {
            "title": title or "Quick Add Questions",
            "subject": inferred_subject,
            "chapter": "Imported Questions",
            "question_count": len(candidates),
        },
        "warnings": warnings,
    }
