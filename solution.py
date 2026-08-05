"""Starter policy-impact classifier; this is the only agent-editable code."""
from __future__ import annotations

import json
from typing import Any

SYSTEM_PROMPT = """You compare a regulation with an organization's policy.
Return JSON with exactly one key, severity: NONE, LOW, MEDIUM, or HIGH.
Use NONE for no meaningful impact, LOW for limited impact, MEDIUM for notable
impact, and HIGH for major impact. Consider the supplied texts carefully and
choose the single best label. Do not use outside facts."""


def classify(client: Any, model: str, example: dict[str, Any]) -> str:
    """Classify one label-free example through the Responses JSON mode."""
    response = client.responses.create(
        model=model,
        temperature=0,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "Classify this example:\n" + json.dumps(example),
            },
        ],
        text={"format": {"type": "json_object"}},
    )
    payload = json.loads(response.output_text)
    if not isinstance(payload, dict) or set(payload) != {"severity"}:
        raise ValueError("response must contain exactly severity")
    severity = payload["severity"]
    if severity not in {"NONE", "LOW", "MEDIUM", "HIGH"}:
        raise ValueError("invalid severity")
    return severity
