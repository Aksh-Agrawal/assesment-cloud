"""Tests for PyMuPDF PDF parsing and question extraction."""

import pymupdf
import pytest

from backend.app.services.pdf_parser import (
    PdfParseError,
    ScannedPdfError,
    parse_pdf_questions,
)


def _create_test_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 50), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_clean_digital_mcq_pdf():
    content = """
Cell Biology Quiz

1. Which organelle is known as the powerhouse of the cell?
(A) Ribosome
(B) Mitochondria
(C) Golgi apparatus
(D) Lysosome
Answer: B
Explanation: Mitochondria generate most of the cell's ATP.

2. What is the primary molecule in plant cell walls?
(A) Cellulose
(B) Peptidoglycan
(C) Chitin
(D) Glycogen
Ans: (A)

3. DNA is transcribed into what molecule during transcription?
(A) tRNA
(B) rRNA
(C) mRNA
(D) Lipid
    """
    pdf_bytes = _create_test_pdf(content)
    result = parse_pdf_questions(pdf_bytes, "Cell Biology Revision")
    questions = result["candidate_questions"]
    assert len(questions) == 3

    assert questions[0]["position"] == 1
    assert "powerhouse" in questions[0]["question_text"]
    assert questions[0]["options"][1]["text"] == "Mitochondria"
    assert questions[0]["correct_key"] == "B"
    assert questions[0]["needs_answer"] is False
    assert "ATP" in questions[0]["explanation"]

    assert questions[1]["position"] == 2
    assert questions[1]["correct_key"] == "A"
    assert questions[1]["needs_answer"] is False

    assert questions[2]["position"] == 3
    assert questions[2]["correct_key"] == ""
    assert questions[2]["needs_answer"] is True  # Needs answer since no answer key for Q3
    assert questions[2]["confidence"] == "needs_answer"

    assert result["metadata"]["subject"] == "Biology"


def test_mcq_with_end_answer_key():
    content = """
Mathematics Assessment

1. What is the value of 2 + 2 * 3?
A. 12
B. 8
C. 10
D. 6

2. Solve for x: 3x - 5 = 10
A. 3
B. 4
C. 5
D. 6

Answer Key:
1. B
2. C
    """
    pdf_bytes = _create_test_pdf(content)
    result = parse_pdf_questions(pdf_bytes, "Math Practice")
    questions = result["candidate_questions"]
    assert len(questions) == 2
    assert questions[0]["correct_key"] == "B"
    assert questions[0]["needs_answer"] is False
    assert questions[1]["correct_key"] == "C"
    assert questions[1]["needs_answer"] is False
    assert result["metadata"]["subject"] == "Mathematics"


def test_scanned_pdf_detection():
    # PDF with essentially no extractable text
    doc = pymupdf.open()
    doc.new_page()  # Blank page (simulates scanned image page)
    data = doc.tobytes()
    doc.close()

    with pytest.raises(ScannedPdfError) as exc_info:
        parse_pdf_questions(data, "Scanned Document")
    assert "scanned PDF" in str(exc_info.value)
    assert "OCR processing is not currently available" in str(exc_info.value)


def test_empty_pdf():
    with pytest.raises(PdfParseError):
        parse_pdf_questions(b"", "Empty")


def test_zero_question_pdf():
    content = "This document contains an essay about Roman history with no multiple choice questions."
    pdf_bytes = _create_test_pdf(content)
    result = parse_pdf_questions(pdf_bytes, "History Essay")
    assert len(result["candidate_questions"]) == 0
    assert len(result["warnings"]) > 0
