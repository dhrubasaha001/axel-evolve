"""Shared output contract for automatically generated agents."""
import json
import re

import ollama

from agents.models import model_for

RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["completed", "failed"]},
        "output": {"type": "string"},
    },
    "required": ["status", "output"],
    "additionalProperties": False,
}

# Legacy agents can still return plain text. Catch common explicit failures.
_FAILURE = re.compile(
    r"^(?:sorry[,!.]?\s+|i(?:'m| am) sorry[,!.]?\s+)?"
    r"(?:(?:i|we) (?:cannot|can't|couldn't|am unable to|are unable to) "
    r"(?:complete|perform|fulfill|comply|help|assist|execute)\b|"
    r"unable to complete\b|task failed\b)",
    re.I,
)


def usable_output(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not _FAILURE.match(value.strip())


def run_skill(skill: str, task: str, skill_content: str) -> str | None:
    if not task or not task.strip() or not skill_content or not skill_content.strip():
        raise ValueError("Task and skill instructions are required.")
    response = ollama.chat(
        model=model_for("agent", skill),
        format=RESULT_SCHEMA,
        messages=[
            {"role": "system", "content": (
                f"You specialize in {skill}. Use the following skill guidance:\n{skill_content}\n"
                "Return JSON with status and output. Use completed only if output contains "
                "the requested deliverable. Otherwise use failed and explain the obstacle. "
                "Never claim to have run code or performed external actions without evidence."
            )},
            {"role": "user", "content": task},
        ],
    )
    result = json.loads(response["message"]["content"])
    if not isinstance(result, dict) or result.get("status") != "completed":
        return None
    output = result.get("output")
    return output.strip() if usable_output(output) else None
