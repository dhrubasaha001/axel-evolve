"""Select installed local specialists, with explicit overrides for each role."""
import os
import re

import httpx
import ollama


def model_for(role: str, skill: str = "") -> str:
    skill_key = re.sub("[^A-Z0-9]+", "_", skill.upper()).strip("_")
    specific = os.getenv(f"AXEL_SKILL_{skill_key}_MODEL") if skill_key else None
    override = specific or os.getenv(f"AXEL_{role.upper()}_MODEL") or os.getenv("AXEL_MODEL")
    if override:
        return override

    candidates = ()
    if role == "evaluator":
        candidates = ("gemma2:9b", "gemma2:latest")
    elif role == "agent" and set(skill_key.split("_")).intersection(
        {"PYTHON", "CODING", "PROGRAMMING", "JAVASCRIPT", "TYPESCRIPT", "SQL", "JAVA", "RUST"}
    ):
        candidates = ("qwen2.5-coder:latest", "qwen2.5-coder:14b")
    if candidates:
        try:
            installed = {entry.model for entry in ollama.list().models}
        except (ConnectionError, httpx.TransportError, ollama.ResponseError, OSError):
            installed = set()
        for model in candidates:
            if model in installed:
                return model
    return "llama3"
