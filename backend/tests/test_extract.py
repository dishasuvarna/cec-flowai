"""Brochure reading: names, organizers and dates from PDFs, images and plain text."""
import io
from datetime import date

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.pdf_extract import (_collapse_doubled, extract_hackathon_from_file, extract_hackathon_from_text, kind_of,
                             read_text)

POSTER = """FINTECH
INNOVATION HACKATHON 2026
Three-Day Residential Boot Camp
on 4, 5 & 6 December 2026
Last date to register: 20 November 2026
ORGANISED BY OUTREACH PARTNER
St Aloysius Foundation
"""


def test_title_split_across_lines_and_multi_day_range():
    m = extract_hackathon_from_text(POSTER, "x.pdf")
    assert m["name"] == "Fintech Innovation Hackathon 2026"
    assert m["organizer"] == "St Aloysius Foundation"
    assert (m["start_date"], m["end_date"]) == (date(2026, 12, 4), date(2026, 12, 6))
    assert m["semester"] == "2026-ODD" and m["warnings"] == []


@pytest.mark.parametrize("line,start,end", [
    ("Dates: 4-6 Dec 2026", date(2026, 12, 4), date(2026, 12, 6)),
    ("On 4th and 5th December 2026", date(2026, 12, 4), date(2026, 12, 5)),
    ("December 12-13, 2026", date(2026, 12, 12), date(2026, 12, 13)),
    ("30 Nov - 2 Dec 2026", date(2026, 11, 30), date(2026, 12, 2)),
    ("Date: 15/01/2027", date(2027, 1, 15), date(2027, 1, 15)),
    ("Date: 2027-01-15", date(2027, 1, 15), date(2027, 1, 15)),
])
def test_date_formats(line, start, end):
    m = extract_hackathon_from_text(f"Code Sprint Hackathon\n{line}\n", "x.pdf")
    assert (m["start_date"], m["end_date"]) == (start, end)


def test_registration_deadline_is_not_the_event_date():
    m = extract_hackathon_from_text("Code Sprint Hackathon\nRegistration deadline: 1 November 2026\nEvent on 10 December 2026", "x")
    assert m["start_date"] == date(2026, 12, 10)


def test_missing_dates_are_reported_not_guessed():
    m = extract_hackathon_from_text("Code Sprint Hackathon\nComing soon", "x")
    assert m["start_date"] is None and any("Dates" in w for w in m["warnings"])


def test_doubled_bold_text_is_collapsed():
    assert _collapse_doubled("KKKKnnnnoooowwwwlllleeeeddddggggeeee BBaacckk") == "Knowledge Back"


def _poster_image() -> bytes:
    img = Image.new("RGB", (1600, 1100), "white")
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 56)
    except OSError:
        pytest.skip("no TTF font available for the OCR test")
    y = 60
    for ln in POSTER.splitlines():
        d.text((60, y), ln, fill="black", font=f)
        y += 120
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_image_upload_is_read_with_ocr():
    pytest.importorskip("pytesseract")
    import shutil
    if not shutil.which("tesseract"):
        pytest.skip("tesseract not installed")
    raw = _poster_image()
    assert kind_of(raw) == "image"
    m = extract_hackathon_from_file(raw, "poster.png")
    assert m["start_date"] == date(2026, 12, 4) and m["end_date"] == date(2026, 12, 6)
    assert "Hackathon" in m["name"] and m["source"] == "image"


def test_scanned_pdf_falls_back_to_ocr(tmp_path):
    pytest.importorskip("pytesseract")
    import shutil
    if not shutil.which("tesseract"):
        pytest.skip("tesseract not installed")
    img = Image.open(io.BytesIO(_poster_image())).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "PDF")
    m = extract_hackathon_from_file(buf.getvalue(), "scan.pdf")
    assert m["start_date"] == date(2026, 12, 4) and m["source"] == "pdf"


def test_unsupported_file_is_rejected():
    with pytest.raises(ValueError):
        read_text(b"PK\x03\x04 not a brochure")
