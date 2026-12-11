"""Multi-agent advisory pipeline: Understanding -> Classification -> PolicyRetrieval -> TaskAssignment.
Agents are read-only advisors. Output is validated by guard.clean and stored in AISuggestion."""
from apps.policies.retriever import search
from . import guard
from .llm import complete_json
from .models import AISuggestion

KEYWORDS = {"HACKATHON": ["hackathon", "hack"], "CONFERENCE": ["conference", "symposium", "paper"],
            "WORKSHOP": ["workshop", "training", "bootcamp"], "SPORTS": ["tournament", "sports", "match"],
            "CULTURAL": ["cultural", "fest", "dance", "music"], "COMPETITION": ["competition", "contest", "challenge"]}


def understanding_agent(app):
    llm = complete_json("Summarise this event request in <=2 sentences. JSON: {\"summary\": str}",
                        f"{app.event_name} by {app.organizer}. {app.description}")
    summary = (llm or {}).get("summary") or f"{app.team_name} requests permission to attend '{app.event_name}' " \
        f"({app.organizer}) from {app.start_date} to {app.end_date}, {app.mode.lower()}."
    return guard.clean({"summary": summary}, {"summary"})


def classification_agent(app):
    text = f"{app.event_name} {app.description}".lower()
    t = next((k for k, ws in KEYWORDS.items() if any(w in text for w in ws)), "OTHER")
    return {"event_type": guard.valid_event_type(t), "confidence": "heuristic"}


def policy_agent(app, event_type):
    q = f"{event_type} external event permission attendance"
    if app.financial_support_requested:
        q += " financial support"
    hits = search(q)
    # verbatim chunks + citations only; if nothing found we say so rather than invent rules
    return {"policies": hits, "note": None if hits else "No matching policy found in knowledge base"}, \
        [{"chunk_id": h["chunk_id"], "source": h["source"], "section": h["section"]} for h in hits]


def task_agent(app):
    tasks = []
    if not app.description:
        tasks.append("Add an event description")
    if app.mode == "OFFLINE" and not app.venue:
        tasks.append("Provide the event venue")
    if app.financial_support_requested and not app.amount_requested:
        tasks.append("Specify the amount of financial support requested")
    tasks.append("Collect subject-wise missed-class work from the subject faculty")
    tasks.append("Inform parents (automatic on submission)")
    return {"suggested_tasks": tasks}


def run_pipeline(app):
    u = understanding_agent(app)
    c = classification_agent(app)
    p, cites = policy_agent(app, c["event_type"])
    t = task_agent(app)
    for name, out, ci in (("understanding", u, []), ("classification", c, []), ("policy", p, cites), ("task", t, [])):
        AISuggestion.objects.create(application=app, agent=name, output=out, citations=ci)
    return {**u, **c, **t, "policy_citations": cites, "policy_note": p["note"],
            "disclaimer": "Advisory only. Approvals are made by human approvers via the rule-based workflow."}
