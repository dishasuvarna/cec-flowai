"""Deterministic guard: validates every agent output before it is stored."""
FORBIDDEN_KEYS = {"decision", "approve", "approved", "reject", "status", "routing", "approver", "eligibility"}
EVENT_TYPES = {"HACKATHON", "CONFERENCE", "WORKSHOP", "SPORTS", "CULTURAL", "COMPETITION", "OTHER"}


def clean(output: dict, allowed_keys: set) -> dict:
    return {k: v for k, v in output.items() if k in allowed_keys and k not in FORBIDDEN_KEYS}


def valid_event_type(v):
    return v if v in EVENT_TYPES else "OTHER"
