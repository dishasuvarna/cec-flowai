"""Event Discovery Agent: turns a link, pasted text or a calendar feed into a registered hackathon.

URL fetching is restricted to public web addresses (no localhost / private networks) because the server
makes the request on behalf of a user.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from datetime import date, datetime
from html import unescape
from typing import List, Optional, Tuple
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from . import config, llm
from .agents import Step, log_step
from .models import Hackathon, User
from .notify import notify
from .pdf_extract import _semester_for, extract_hackathon_from_text

AGENT = "Event Discovery Agent"
MAX_BYTES = 1_500_000


def check_public_url(url: str) -> str:
    """Raises ValueError unless the URL is http(s) and every address it resolves to is public."""
    p = urlparse(url.strip())
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("Only http and https links are allowed")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except OSError:
        raise ValueError("Could not resolve that address")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError("That address is not a public website")
    return p.geturl()


def html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h\d|tr)>", "\n", html)
    text = unescape(re.sub(r"(?s)<[^>]+>", " ", html))
    return "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines() if ln.strip())


def fetch_text(url: str, hops: int = 3) -> str:
    """GET a public page. Redirects are followed by hand so every hop is checked again."""
    for _ in range(hops + 1):
        safe = check_public_url(url)
        r = httpx.get(safe, timeout=15, follow_redirects=False, headers={"User-Agent": "FlowAI-EventDiscovery/1.0"})
        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
            url = str(httpx.URL(safe).join(r.headers["location"]))
            continue
        r.raise_for_status()
        return r.text[:MAX_BYTES]
    raise ValueError("Too many redirects")


def extract(text: str, fallback_name: str = "Hackathon Event") -> dict:
    """Rules first; if an LLM key is set it fixes fields the rules missed. Dates are always validated."""
    meta = extract_hackathon_from_text(text, fallback_name)
    ai = llm.complete_json(
        "Extract the hackathon from this web page text. Return {\"name\": str, \"organizer\": str, "
        "\"start_date\": \"YYYY-MM-DD\", \"end_date\": \"YYYY-MM-DD\"}. Use null for anything not stated.",
        f"<request_data>\n{text[:6000]}\n</request_data>", fast=True, max_tokens=250)
    if ai:
        try:
            s = date.fromisoformat(str(ai.get("start_date")))
            e = date.fromisoformat(str(ai.get("end_date") or ai.get("start_date")))
            if e >= s:
                meta["start_date"], meta["end_date"], meta["semester"] = s, e, _semester_for(s)
        except (TypeError, ValueError):
            pass
        for k in ("name", "organizer"):
            if isinstance(ai.get(k), str) and ai[k].strip():
                meta[k] = ai[k].strip()[:150]
    return meta


def parse_ics(text: str) -> List[dict]:
    """Minimal VEVENT reader (SUMMARY, DTSTART, DTEND, LOCATION)."""
    text = re.sub(r"\r?\n[ \t]", "", text)
    events = []
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S):
        def field(n):
            m = re.search(rf"^{n}[^:\n]*:(.*)$", block, re.M)
            return m.group(1).strip() if m else ""
        def day(v):
            m = re.match(r"(\d{4})(\d{2})(\d{2})", v)
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
        s, e = day(field("DTSTART")), day(field("DTEND"))
        if not s or not field("SUMMARY"):
            continue
        if e and "VALUE=DATE" in block and e > s:      # all-day DTEND is exclusive
            e = date.fromordinal(e.toordinal() - 1)
        events.append({"name": field("SUMMARY").replace("\\,", ",")[:150],
                       "organizer": field("LOCATION").replace("\\,", ",")[:150],
                       "start_date": s, "end_date": e if e and e >= s else s, "semester": _semester_for(s)})
    return events


def register(db: Session, meta: dict, brochure_path: Optional[str] = None) -> Tuple[Hackathon, bool]:
    """Creates the hackathon unless one with the same name and start date exists."""
    dup = db.query(Hackathon).filter(Hackathon.start_date == meta["start_date"]).all()
    for h in dup:
        if h.name.strip().lower() == meta["name"].strip().lower():
            return h, False
    h = Hackathon(name=meta["name"], organizer=meta.get("organizer", ""), start_date=meta["start_date"],
                  end_date=meta["end_date"], semester=meta["semester"], brochure_path=brochure_path)
    db.add(h)
    db.flush()
    return h, True


def announce(db: Session, h: Hackathon):
    """One in-app note to every student; coordinator and HOD are also pushed to email/Telegram."""
    msg = f"New hackathon: {h.name} ({h.start_date:%d-%m-%Y} to {h.end_date:%d-%m-%Y}). Form a team in Hackathons."
    for u in db.query(User).filter(User.role == "student").all():
        notify(db, u.id, msg, push=False)
    for u in db.query(User).filter(User.role.in_(["hod", "coordinator"])).all():
        notify(db, u.id, msg)


def poll_feeds(db: Session) -> List[Step]:
    steps: List[Step] = []
    for url in config.EVENT_FEEDS:
        try:
            events = parse_ics(fetch_text(url))
        except Exception as e:
            s = Step(AGENT, "Feed unreachable", f"{url}: {str(e)[:120]}", status="warn")
            log_step(db, None, s, "system", None)
            steps.append(s)
            continue
        for meta in events:
            if meta["end_date"] < date.today():
                continue
            h, created = register(db, meta)
            if created:
                announce(db, h)
                s = Step(AGENT, f"Added '{h.name}' from feed", f"{h.start_date:%d-%m-%Y} to {h.end_date:%d-%m-%Y}")
                log_step(db, None, s, "hackathon", h.id)
                steps.append(s)
    return steps
