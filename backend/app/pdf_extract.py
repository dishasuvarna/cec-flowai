"""Extract hackathon metadata (name, organizer, dates, semester) from an uploaded PDF."""
import io
import re
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pdfplumber

DATE_PATTERNS = [
    (r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", "%Y-%m-%d"),
    (r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", "%d/%m/%Y"),
    (r"\b(\d{1,2})-(\d{1,2})-(\d{4})\b", "%d-%m-%Y"),
    (r"\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4})\b", None),
    (r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4})\b", None),
]


def _parse_dates(text: str) -> list[date]:
    found: list[date] = []
    for pat, fmt in DATE_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            raw = m.group(0).replace(",", "")
            if fmt:
                try:
                    found.append(datetime.strptime(raw, fmt).date())
                except ValueError:
                    pass
            else:
                for f in ("%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y"):
                    try:
                        found.append(datetime.strptime(raw, f).date())
                        break
                    except ValueError:
                        continue
    # Preserve order, deduplicate
    unique: list[date] = []
    for d in found:
        if d not in unique:
            unique.append(d)
    return unique


def _match_field(text: str, labels: tuple[str, ...]) -> Optional[str]:
    for line in text.splitlines():
        clean = line.strip()
        for lbl in labels:
            m = re.match(rf"^(?:{lbl})\s*[:\-–]\s*(.+)$", clean, re.IGNORECASE)
            if m and m.group(1).strip():
                return m.group(1).strip()[:150]
    return None


def _semester_for(d: date) -> str:
    return f"{d.year}-ODD" if d.month >= 7 else f"{d.year - 1}-EVEN"


def extract_hackathon_from_pdf(raw_bytes: bytes, filename: str = "hackathon.pdf") -> dict:
    text = ""
    try:
        with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
            text = "\n".join((p.extract_text() or "") for p in pdf.pages[:5])
    except Exception:
        text = ""
    return extract_hackathon_from_text(text, filename)


def extract_hackathon_from_text(text: str, filename: str = "hackathon") -> dict:
    """Same extraction for any text: a brochure PDF, a web page or a pasted announcement."""
    name = _match_field(text, ("Name of the Event", "Event Name", "Hackathon Name", "Hackathon", "Event", "Title"))
    if not name:
        lines = [ln.strip() for ln in text.splitlines() if len(ln.strip()) >= 4]
        name = (lines[0][:120] if lines else Path(filename).stem.replace("_", " ").replace("-", " ").strip()) or "Hackathon Event"

    organizer = _match_field(text, ("Organizing Institution", "Organised by", "Organized by", "Organizer", "Institution", "College", "Host"))
    if not organizer:
        for ln in text.splitlines():
            if any(k in ln.lower() for k in ("institute", "college", "university", "ieee", "acm")):
                organizer = ln.strip()[:150]
                break

    dates = _parse_dates(text)
    start = dates[0] if dates else date.today()
    end = dates[1] if len(dates) > 1 and dates[1] >= start else start

    return {
        "name": name,
        "organizer": organizer or "",
        "start_date": start,
        "end_date": end,
        "semester": _semester_for(start),
    }
