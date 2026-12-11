"""LLM abstraction. Default 'mock' needs no API key. Set LLM_PROVIDER=anthropic + ANTHROPIC_API_KEY + LLM_MODEL."""
import json
from django.conf import settings


def complete_json(system, prompt):
    """Returns dict or None (None => caller falls back to deterministic heuristics)."""
    if settings.LLM_PROVIDER != "anthropic" or not settings.LLM_MODEL:
        return None
    try:
        import anthropic
        r = anthropic.Anthropic().messages.create(model=settings.LLM_MODEL, max_tokens=600, system=system,
                                                  messages=[{"role": "user", "content": prompt}])
        return json.loads(r.content[0].text)
    except Exception:
        return None
