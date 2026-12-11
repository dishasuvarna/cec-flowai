"""Policy retriever. Returns verbatim chunks with citations. Never generates rules.
Hackathon baseline: keyword scoring. Swap `search` body for pgvector cosine search later."""
import re

from .models import PolicyChunk

_tok = lambda s: set(re.findall(r"[a-z0-9]+", s.lower()))


def search(query, k=4):
    q = _tok(query)
    scored = []
    for c in PolicyChunk.objects.filter(document__is_active=True).select_related("document"):
        score = len(q & _tok(c.text + " " + c.section_ref))
        if score:
            scored.append((score, c))
    scored.sort(key=lambda x: -x[0])
    return [{"chunk_id": c.id, "source": c.document.source_ref, "title": c.document.title,
             "section": c.section_ref, "text": c.text, "score": s} for s, c in scored[:k]]
