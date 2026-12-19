"""Domain logic for the Interview Helper.

No neuros imports — this module is independently testable and usable.
"""

from __future__ import annotations


DEFAULT_ROLE = "Software Engineer"
DEFAULT_COMPANY = "Acme Corp"
DEFAULT_DESCRIPTION = (
    "We are looking for a backend engineer with experience in distributed systems, "
    "Python, and cloud infrastructure. You will design, build, and operate services "
    "at scale, collaborate with product teams, and mentor junior engineers."
)


def get_default_role_config() -> dict:
    """Return a default role config for standalone / test use."""
    return {
        "role": DEFAULT_ROLE,
        "company": DEFAULT_COMPANY,
        "description": DEFAULT_DESCRIPTION,
    }


def fetch_job_context(role: str, company: str, description: str) -> dict:
    """Build a structured context dict from raw job description inputs.

    Production implementations could call a resume store, extract skills from a
    JD parser, or pull Glassdoor data. This stub returns a deterministic
    structure so the workflow runs offline and in tests without network access.
    """
    keywords = _extract_keywords(description)
    return {
        "role": role,
        "company": company,
        "description": description,
        "keywords": keywords,
        "note": "stub — replace with real JD parser / resume store",
    }


def _extract_keywords(text: str) -> list[str]:
    """Return a stable list of capitalised keywords found in the text."""
    candidates = [
        "Python", "distributed systems", "cloud", "infrastructure", "scale",
        "backend", "frontend", "API", "SQL", "Kubernetes", "CI/CD",
        "mentoring", "product", "agile", "data", "ML",
    ]
    return sorted({kw for kw in candidates if kw.lower() in text.lower()})


def build_prep_prompt(context: dict) -> str:
    """Format job context into a concise LLM prompt for interview prep."""
    keywords_line = ", ".join(context["keywords"]) if context["keywords"] else "general"
    lines = [
        f"Interview prep — {context['role']} at {context['company']}",
        "",
        "Job description excerpt:",
        f"  {context['description'][:300]}",
        "",
        f"Key themes: {keywords_line}",
        "",
        "Task: Generate a concise interview prep pack.",
        "Output JSON: {",
        '  "themes": [str],',
        '  "questions": [{"question": str, "framework": str}],',
        '  "tips": [str]',
        "}",
    ]
    return "\n".join(lines)


def parse_prep_output(raw: dict) -> dict:
    """Validate and normalise the agent's JSON output."""
    themes = [str(t) for t in raw.get("themes", []) if isinstance(t, str)]
    questions = [
        {
            "question": str(q.get("question", "")),
            "framework": str(q.get("framework", "")),
        }
        for q in raw.get("questions", [])
        if isinstance(q, dict) and q.get("question")
    ]
    tips = [str(t) for t in raw.get("tips", []) if isinstance(t, str)]
    if not questions:
        raise ValueError("Agent output missing 'questions' field")
    return {"themes": themes, "questions": questions, "tips": tips}
