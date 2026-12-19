"""Level-2 Interview Helper prep-session workflow.

Orchestrates: context fetch (step) → LLM coaching (agent, cached) → artifact.

Domain logic lives in src/interview.py and is free of neuros imports.
The agent function (_call_coach) is the only point that invokes an LLM;
swap it for a real model call in production.
"""

from __future__ import annotations

from typing import Any

import neuros
from src.interview import (
    build_prep_prompt,
    fetch_job_context,
    get_default_role_config,
    parse_prep_output,
)


def _call_coach(prompt: str) -> tuple[dict, int]:
    """Agent function called by neuros.agent().

    Returns (output_dict, tokens_used).  Replace the stub body with a real
    Claude / model-API call; the token count drives the 0-token-skip cache.
    The stub returns a fixed token count so tests record a stable baseline.
    """
    # Stub output — replace with:
    #   response = anthropic_client.messages.create(...)
    #   return (json.loads(response.content[0].text), response.usage.input_tokens + response.usage.output_tokens)
    output = {
        "themes": ["distributed systems", "mentoring", "system design"],
        "questions": [
            {
                "question": "Describe a time you designed a system that needed to scale.",
                "framework": "STAR — Situation, Task, Action, Result",
            },
            {
                "question": "How do you approach mentoring junior engineers?",
                "framework": "STAR — focus on impact and growth",
            },
        ],
        "tips": [
            "Bring concrete examples of production incidents you resolved.",
            "Quantify scale: requests/sec, data volume, team size.",
        ],
        "_prompt_chars": len(prompt),
    }
    tokens = len(prompt) // 4  # ~1 token per 4 chars: stable, deterministic stub baseline
    return (output, tokens)


_PREP_SCHEMA = {
    "type": "object",
    "required": ["themes", "questions", "tips"],
    "properties": {
        "themes": {"type": "array", "items": {"type": "string"}},
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["question", "framework"],
                "properties": {
                    "question": {"type": "string", "minLength": 1},
                    "framework": {"type": "string"},
                },
            },
        },
        "tips": {"type": "array", "items": {"type": "string"}},
    },
}


@neuros.workflow(name="prep-session", project="interview-helper", token_budget=40_000)
def run_prep_session(
    role: str | None = None,
    company: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """On-demand interview prep workflow.

    Runs locally without the NeurOs service.  Identical inputs return a
    0-token cache hit on the agent step.

    Args:
        role:        Job title (e.g. "Staff Engineer").  Defaults to config default.
        company:     Company name.  Defaults to config default.
        description: Job description text.  Defaults to config default.

    Returns:
        The neuros artifact record (id, run_id, name, kind, digest, content, …).
    """
    defaults = get_default_role_config()
    resolved_role = role or defaults["role"]
    resolved_company = company or defaults["company"]
    resolved_description = description or defaults["description"]

    # Deterministic step: context fetch is checkpointed so a crash-resume skips it.
    context: dict = neuros.step(
        "fetch-context",
        fn=fetch_job_context,
        args=[resolved_role, resolved_company, resolved_description],
    )

    # Agent step: SHA-256 input hash ensures identical inputs cost 0 tokens.
    prompt = build_prep_prompt(context)
    raw_prep: dict = neuros.agent(
        "coach",
        fn=_call_coach,
        inputs={"prompt": prompt},
        schema=_PREP_SCHEMA,
    )

    prep = parse_prep_output(raw_prep)

    rec = neuros.artifact(
        "prep-session",
        kind="interview-prep",
        content=prep,
        metadata={
            "role": resolved_role,
            "company": resolved_company,
        },
    )
    return rec
