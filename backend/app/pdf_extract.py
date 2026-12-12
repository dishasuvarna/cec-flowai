"""Extract hackathon metadata (name, organizer, dates, semester) from a brochure PDF, a photo/screenshot
of a poster, a web page or pasted text.

Order of work: read text layer -> OCR if there is none (scans, images) -> rules -> optional LLM check.
Anything that could not be found is returned as None (never guessed) and listed in `warnings`,
so the UI can ask the person to fill it in instead of silently saving a wrong value.
"""
import io
import re
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

import pdfplumber

from . import llm

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
MONTH_RE = r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
ORD = r"(?:st|nd|rd|th)?"
SEP = r"\s*(?:,|&|and|-|–|—|to|till|until)\s*"

EVENT_WORDS = r"(?:hackathon|hackfest|hack\s?day|datathon|codeathon|ideathon|buildathon|innovation challenge|summit|challenge|competition)"
# a date written near these words is not the event date
NOT_EVENT_DATE = re.compile(
    r"deadline|last date|register(?:ed)? by|registration (?:closes|ends)|submit(?:ted)? by|submission|"
    r"results?|announce|shortlist|notification|before", re.I)

LABELS = r"(?:organis(?:ed|ing)|organiz(?:ed|ing)|hosted|presented|conducted)\s*(?:by|institution)|organi[sz]er|host(?:ing)? institution"
OTHER_LABELS = re.compile(r"^(outreach partner|knowledge partner|supported by|sponsored by|powered by|in association with|"
                          r"associate partner|technology partner|partner)s?\b", re.I)


# ---------------------------------------------------------------- reading the file
def _collapse_doubled(text: str) -> str:
    """Bold text in some PDFs is drawn two to four times, giving 'KKKKnnnnoooowwww'. Collapse such words."""
    def fix(m):
        w = m.group(0)
        for k in (4, 3, 2):
            if len(w) >= 2 * k and len(w) % k == 0 and all(len(set(w[i:i + k])) == 1 for i in range(0, len(w), k)):
                return w[::k]
        return w
    return re.sub(r"\S{4,}", fix, text)


def _ocr_image(img) -> str:
    try:
        import pytesseract
        from PIL import ImageOps
    except ImportError:
        raise ValueError("Reading images needs OCR: install the 'pytesseract' package and the Tesseract program on the server")
    img = ImageOps.exif_transpose(img).convert("L")
    if max(img.size) < 1600:                       # small phone screenshots read better when enlarged
        f = 1600 / max(img.size)
        img = img.resize((int(img.width * f), int(img.height * f)))
    img = ImageOps.autocontrast(img)
    try:
        return pytesseract.image_to_string(img, config="--psm 3")
    except pytesseract.TesseractNotFoundError:
        raise ValueError("Tesseract OCR is not installed on the server (apt install tesseract-ocr)")


def kind_of(raw: bytes) -> str:
    if raw[:5] == b"%PDF-":
        return "pdf"
    if raw[:8] == b"\x89PNG\r\n\x1a\n" or raw[:3] == b"\xff\xd8\xff" or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP") \
            or raw[:2] == b"BM" or raw[:4] in (b"GIF8", b"II*\x00", b"MM\x00*"):
        return "image"
    return "unknown"


def media_type_of(raw: bytes) -> str:
    if raw[:5] == b"%PDF-":
        return "application/pdf"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:4] == b"RIFF":
        return "image/webp"
    return "application/octet-stream"


def read_text(raw: bytes, max_pages: int = 6) -> str:
    """Text of a PDF or an image. Scanned PDFs and images go through OCR."""
    kind = kind_of(raw)
    if kind == "image":
        from PIL import Image
        return _ocr_image(Image.open(io.BytesIO(raw)))
    if kind != "pdf":
        raise ValueError("Please upload a PDF or an image (PNG, JPG, WEBP)")
    pages_text: List[str] = []
    try:
        with pdfplumber.open(io.BytesIO(raw)) as pdf:
            pages = pdf.pages[:max_pages]
            for p in pages:
                try:
                    t = p.dedupe_chars(tolerance=1).extract_text() or ""
                except Exception:
                    t = p.extract_text() or ""
                pages_text.append(_collapse_doubled(t))
            if sum(len(t.strip()) for t in pages_text) < 40:           # scan / poster exported as picture
                pages_text = []
                for p in pages:
                    pages_text.append(_ocr_image(p.to_image(resolution=220).original))
    except ValueError:
        raise
    except Exception:
        raise ValueError("That PDF could not be read. Try a different copy or upload a screenshot of the poster")
    return "\n".join(pages_text)


# ---------------------------------------------------------------- dates
def _month(s: str) -> int:
    return MONTHS[s[:3].lower()]


def _mk(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _find_ranges(text: str) -> List[dict]:
    """Every date or date range in the text, with the words around it. Returns dicts: start, end, ctx, pos."""
    out: List[dict] = []
    taken: List[tuple] = []

    def add(m, s, e):
        if not s or not e or e < s:
            return
        if any(a <= m.start() < b for a, b in taken):
            return
        taken.append((m.start(), m.end()))
        ls = text.rfind("\n", 0, m.start()) + 1                      # same line only: a deadline on the line above
        le = text.find("\n", m.end())                                # must not disqualify this date
        ctx = text[max(ls, m.start() - 70): m.start()] + " " + text[m.end(): min(le if le != -1 else len(text), m.end() + 50)]
        out.append({"start": s, "end": e, "end_pos": m.end(), "ctx": ctx, "pos": m.start()})

    # 30 Nov - 2 Dec 2026  /  30th November to 2nd December, 2026
    for m in re.finditer(rf"\b(\d{{1,2}}){ORD}\s*{MONTH_RE}?\s*(?:-|–|—|to|till|until)\s*(\d{{1,2}}){ORD}\s+(?:of\s+)?{MONTH_RE},?\s*(\d{{4}})", text, re.I):
        d1, m1, d2, m2, y = m.group(1), m.group(2), m.group(3), m.group(4), int(m.group(5))
        mm2 = _month(m2)
        mm1 = _month(m1) if m1 else mm2
        y1 = y - 1 if mm1 > mm2 else y
        add(m, _mk(y1, mm1, int(d1)), _mk(y, mm2, int(d2)))

    # 4, 5 & 6 December 2026  /  4-6 Dec 2026  /  4th and 5th December 2026  /  12 December 2026
    for m in re.finditer(rf"\b(\d{{1,2}}{ORD}(?:{SEP}\d{{1,2}}{ORD})*)\s+(?:of\s+)?{MONTH_RE},?\s*(\d{{4}})", text, re.I):
        days = [int(x) for x in re.findall(r"\d{1,2}", m.group(1))]
        mo, y = _month(m.group(2)), int(m.group(3))
        add(m, _mk(y, mo, min(days)), _mk(y, mo, max(days)))

    # December 4-6, 2026  /  Dec 4, 5 & 6, 2026  /  December 6, 2026
    for m in re.finditer(rf"\b{MONTH_RE}\s+(\d{{1,2}}{ORD}(?:{SEP}\d{{1,2}}{ORD})*),?\s*(\d{{4}})", text, re.I):
        days = [int(x) for x in re.findall(r"\d{1,2}", m.group(2))]
        mo, y = _month(m.group(1)), int(m.group(3))
        add(m, _mk(y, mo, min(days)), _mk(y, mo, max(days)))

    # 2026-12-04 and 04/12/2026, 04-12-2026, 04.12.2026 (day first, as written in India)
    for m in re.finditer(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text):
        d = _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        add(m, d, d)
    for m in re.finditer(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b", text):
        d = _mk(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        add(m, d, d)

    out.sort(key=lambda r: r["pos"])
    merged: List[dict] = []
    for r in out:                                          # '21/12/2026 to 22/12/2026' -> one range
        prev = merged[-1] if merged else None
        if prev and prev["start"] == prev["end"] and r["start"] == r["end"] and r["start"] > prev["start"] \
                and re.fullmatch(r"\s*(?:to|till|until|-|–|—|&|and)\s*", text[prev["end_pos"]:r["pos"]], re.I):
            prev["end"], prev["end_pos"] = r["end"], r["end_pos"]
            continue
        merged.append(r)
    return merged


def _parse_dates(text: str) -> List[date]:
    """Kept for compatibility: every start/end date found, in reading order, without duplicates."""
    seen: List[date] = []
    for r in _find_ranges(text):
        for d in (r["start"], r["end"]):
            if d not in seen:
                seen.append(d)
    return seen


def _pick_event_dates(text: str):
    cands = _find_ranges(text)
    if not cands:
        return None, None
    good = [c for c in cands if not NOT_EVENT_DATE.search(c["ctx"])] or cands

    def score(c):
        s = 0
        if c["end"] > c["start"]:
            s += 3                                              # a multi-day range is almost always the event
        if re.search(r"\bon\b|\bdates?\b|\bwhen\b|\bvenue\b|boot ?camp|event|hackathon|residential|from", c["ctx"], re.I):
            s += 2
        return (-s, c["pos"])
    best = sorted(good, key=score)[0]
    return best["start"], best["end"]


def _semester_for(d: date) -> str:
    return f"{d.year}-ODD" if d.month >= 7 else f"{d.year - 1}-EVEN"


# ---------------------------------------------------------------- name and organizer
def _lines(text: str) -> List[str]:
    return [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines() if ln.strip()]


def _match_field(text: str, labels: tuple) -> Optional[str]:
    for line in text.splitlines():
        clean = line.strip()
        for lbl in labels:
            m = re.match(rf"^(?:{lbl})\s*[:\-–]\s*(.+)$", clean, re.IGNORECASE)
            if m and m.group(1).strip():
                return m.group(1).strip()[:150]
    return None


def _nice_case(s: str) -> str:
    if s.isupper():
        return " ".join(w if (len(w) <= 3 and w.isalpha() and w in ("IEEE", "ACM", "AI", "ML", "IT", "IoT")) or w.isdigit()
                        else w.capitalize() for w in s.split())
    return s


def _find_name(text: str, filename: str) -> Optional[str]:
    name = _match_field(text, ("Name of the Event", "Event Name", "Hackathon Name", "Title"))
    if name:
        return name
    lines = _lines(text)[:25]
    for i, ln in enumerate(lines):
        if re.search(EVENT_WORDS, ln, re.I) and len(ln) <= 90:
            parts = [ln]
            j = i - 1
            # big posters split the title: 'FINTECH' / 'INNOVATION HACKATHON 2026'
            if j >= 0 and ln.upper() == ln and lines[j].upper() == lines[j] and 1 <= len(lines[j].split()) <= 2 \
                    and not re.search(r"[:@/]|\d|centre|center|institute|college|universit|foundation|school|dept|department", lines[j], re.I):
                parts.insert(0, lines[j])
            title = " ".join(parts)
            # a mixed-case copy of the same title elsewhere ('FinTech Innovation Hackathon 2026') reads better
            for cand in re.finditer(re.escape(title).replace(r"\ ", r"\s+"), text, re.I):
                if not cand.group(0).isupper():
                    return re.sub(r"\s+", " ", cand.group(0))[:150]
            return _nice_case(title)[:150]
    stem = Path(filename).stem
    stem = re.sub(r"^\d{4}-\d{2}-\d{2}[_\- ]*", "", stem)
    stem = re.sub(r"\bpdf\b", "", stem.replace("_", " ").replace("-", " "), flags=re.I).strip()
    return stem or None


def _clean_org(s: str) -> str:
    """OCR of two-column posters glues logo text onto the name ('St Aloysius Foundation GICIC! Bank'): cut at junk."""
    words = []
    for w in s.split():
        if re.search(r"[!|_~=<>\[\]{}\\]", w):
            break
        words.append(w)
    return " ".join(words)[:150] or s[:150]


def _find_organizer(text: str) -> Optional[str]:
    v = _match_field(text, ("Organising Institution", "Organised by", "Organized by", "Organizer", "Hosted by", "Host Institution", "Institution"))
    if v:
        return v
    lines = _lines(text)
    for i, ln in enumerate(lines):
        m = re.match(rf"^(?:{LABELS})\b\s*[:\-–]?\s*(.*)$", ln, re.I)
        if not m:
            continue
        rest = m.group(1).strip()
        if rest and not OTHER_LABELS.match(rest):
            return _clean_org(rest)
        for nxt in lines[i + 1: i + 4]:               # name is on the next line (two-column posters)
            if nxt and not OTHER_LABELS.match(nxt) and not re.search(r"@|https?://|\+?\d[\d ]{7,}", nxt):
                return _clean_org(nxt)
    for ln in lines:                                  # fall back to a short line naming an institution
        if len(ln) <= 80 and not ln.endswith(".") and re.search(r"institute|college|university|foundation|ieee|acm", ln, re.I):
            return ln
    return None


# ---------------------------------------------------------------- public API
def extract_hackathon_from_text(text: str, filename: str = "hackathon") -> dict:
    """Same extraction for any text: a brochure PDF, a web page or a pasted announcement."""
    text = _collapse_doubled(text)
    start, end = _pick_event_dates(text)
    warnings: List[str] = []
    name = _find_name(text, filename)
    organizer = _find_organizer(text)
    if not start:
        warnings.append("Dates were not found. Please enter the start and end date.")
    if not organizer:
        warnings.append("Organizer was not found. Please type it in.")
    if not name:
        warnings.append("Event name was not found. Please type it in.")
    return {
        "name": name or "",
        "organizer": organizer or "",
        "start_date": start,
        "end_date": end or start,
        "semester": _semester_for(start) if start else "",
        "warnings": warnings,
    }


def refine_with_llm(meta: dict, text: str) -> dict:
    """If an LLM key is set, let it correct fields the rules got wrong. Dates must still validate."""
    ai = llm.complete_json(
        "You read hackathon brochures. Return {\"name\": str, \"organizer\": str, \"start_date\": \"YYYY-MM-DD\", "
        "\"end_date\": \"YYYY-MM-DD\"}. name = the full event title exactly as printed (not a single word of it). "
        "organizer = the institution that organises it, not a sponsor or partner. start_date and end_date = the first "
        "and last day of the event itself (a '4, 5 & 6 December 2026' camp is 2026-12-04 to 2026-12-06), never a "
        "registration or submission deadline. Use null for anything not stated.",
        f"<request_data>\n{text[:7000]}\n</request_data>", fast=True, max_tokens=300)
    if not ai:
        return meta
    try:
        s = date.fromisoformat(str(ai.get("start_date")))
        e = date.fromisoformat(str(ai.get("end_date") or ai.get("start_date")))
        if e >= s:
            meta["start_date"], meta["end_date"], meta["semester"] = s, e, _semester_for(s)
            meta["warnings"] = [w for w in meta["warnings"] if not w.startswith("Dates")]
    except (TypeError, ValueError):
        pass
    for k in ("name", "organizer"):
        if isinstance(ai.get(k), str) and ai[k].strip():
            meta[k] = ai[k].strip()[:150]
            meta["warnings"] = [w for w in meta["warnings"] if not w.lower().startswith(k)]
    return meta


def extract_hackathon_from_file(raw: bytes, filename: str = "hackathon.pdf") -> dict:
    """PDF or image -> metadata. Raises ValueError with a message that is safe to show the person."""
    text = read_text(raw)
    if len(text.strip()) < 20:
        raise ValueError("No readable text found in that file. Try a clearer picture or a PDF")
    meta = extract_hackathon_from_text(text, filename)
    meta = refine_with_llm(meta, text)
    meta["source"] = kind_of(raw)
    return meta


# older name, still used by callers
extract_hackathon_from_pdf = extract_hackathon_from_file
