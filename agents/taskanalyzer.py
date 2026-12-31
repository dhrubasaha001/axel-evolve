import json
import re
from typing import Any, TypedDict
import ollama

from agents.models import model_for


class Subtask(TypedDict):
    id: str
    task: str
    skill: str
    fallback_agents: list[str]
    depends_on: list[str]


def analyze_task(
    prompt: str,
    available_skills: list[str],
    available_agents: list[str],
) -> dict[str, Any] | None:
    """Analyze the request and produce a validated multi-agent task plan."""
    response = ollama.chat(
        model=model_for("planner"),
        format="json",
        messages=[
            {
                "role": "system",
                "content": """
                    You are the Axel Evolve task analyzer. Decompose the user's request into the
                    smallest useful ordered subtasks, assigning each subtask exactly one skill
                    from the available skills list. A simple task should still have one subtask.
                    Use exact skill names from the inventory. Each subtask must have a unique
                    short id, a self-contained task description, a skill, a list of fallback
                    agent names, and a list of dependency subtask ids.

                    The primary agent for a subtask is the generated agent for its assigned skill.
                    Only list fallback agents that are present in available_agents, have a
                    different skill, and can reasonably perform that particular subtask. Never
                    invent an agent. If no compatible fallback exists, use an empty list. Dependencies
                    must refer only to earlier subtask ids; use an empty list if there are none.

                    Also return required_skills, available_skills, missing_skills, task_analysis,
                    complexity_level, and potential_challenges. required_skills must include
                    every skill used by a subtask. Return valid JSON only, matching:
                    {
                    "task_analysis": "...",
                    "complexity_level": "high/medium/low",
                    "potential_challenges": "...",
                    "required_skills": [],
                    "available_skills": [],
                    "missing_skills": [],
                    "subtasks": [
                        {
                        "id": "step_1",
                        "task": "...",
                        "skill": "...",
                        "fallback_agents": [],
                        "depends_on": []
                        }
                    ]
                    }
                    """,
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "task": prompt,
                        "available_skills": available_skills,
                        "available_agents": available_agents,
                    }
                ),
            },
        ],
    )

    content = response["message"]["content"]
    try:
        output = json.loads(content)
        if not isinstance(output, dict):
            raise ValueError("Task analyzer response must be a JSON object.")

        available_skill_lookup = {
            skill.casefold(): skill for skill in available_skills
        }
        available_agent_lookup = {
            agent.casefold(): agent for agent in available_agents
        }
        agent_skill_lookup = {
            _agent_name_for_skill(skill): skill for skill in available_skills
        }

        required_skills = _string_list(output.get("required_skills"))
        selected_skills = [
            available_skill_lookup[skill.casefold()]
            for skill in _string_list(output.get("available_skills"))
            if skill.casefold() in available_skill_lookup
        ]
        missing_skills = _string_list(output.get("missing_skills"))
        known_skill_lookup = dict(available_skill_lookup)
        for skill in required_skills + missing_skills:
            if skill.casefold() not in known_skill_lookup:
                known_skill_lookup[skill.casefold()] = skill

        subtasks = _normalize_subtasks(
            output.get("subtasks"),
            known_skill_lookup,
            available_agent_lookup,
            agent_skill_lookup,
            set(required_skills + selected_skills),
        )
        if not subtasks:
            raise ValueError("Task analyzer did not provide any valid subtasks.")

        planned_skills = [subtask["skill"] for subtask in subtasks]
        all_required_skills = _unique_strings(
            required_skills + selected_skills + missing_skills + planned_skills
        )
        unavailable_skills = [
            skill
            for skill in all_required_skills
            if skill.casefold() not in available_skill_lookup
        ]
        output["required_skills"] = all_required_skills
        output["available_skills"] = _unique_strings(selected_skills)
        output["missing_skills"] = _unique_strings(missing_skills + unavailable_skills)
        output["subtasks"] = subtasks
        return output
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        print(f"Task analyzer returned an invalid plan: {error}")
        return None


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _unique_strings(values: list[str]) -> list[str]:
    unique: list[str] = []
    seen: set[str] = set()
    for value in values:
        key = value.casefold()
        if key not in seen:
            unique.append(value.strip())
            seen.add(key)
    return unique


def _normalize_subtasks(
    value: Any,
    available_skills: dict[str, str],
    available_agents: dict[str, str],
    agent_skill_lookup: dict[str, str],
    selected_skills: set[str],
) -> list[Subtask]:
    if not isinstance(value, list):
        raise ValueError("Subtasks must be a list.")

    subtasks: list[Subtask] = []
    seen_ids: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("Each subtask must be a JSON object.")
        task_id = item.get("id")
        task_description = item.get("task")
        skill = item.get("skill")
        if (
            not isinstance(task_id, str)
            or not task_id.strip()
            or task_id.strip() in seen_ids
        ):
            raise ValueError("Subtask ids must be non-empty and unique.")
        if not isinstance(task_description, str) or not task_description.strip():
            raise ValueError(f"Subtask '{task_id}' must have a task description.")
        if not isinstance(skill, str) or skill.casefold() not in available_skills:
            raise ValueError(f"Subtask '{task_id}' uses an unavailable skill.")

        dependencies = _string_list(item.get("depends_on"))
        if any(dependency not in seen_ids for dependency in dependencies):
            raise ValueError(
                f"Subtask '{task_id}' dependencies must reference earlier subtasks."
            )

        canonical_skill = available_skills[skill.casefold()]
        primary_agent_name = _agent_name_for_skill(canonical_skill)
        selected_skill_names = {
            available_skills[name.casefold()].casefold()
            for name in selected_skills
            if name.casefold() in available_skills
        }
        fallback_agents: list[str] = []
        for agent_name in _string_list(item.get("fallback_agents")):
            canonical_agent = available_agents.get(agent_name.casefold())
            fallback_skill = (
                agent_skill_lookup.get(canonical_agent.casefold())
                if canonical_agent is not None
                else None
            )
            if (
                canonical_agent is not None
                and canonical_agent.casefold() != primary_agent_name
                and fallback_skill is not None
                and fallback_skill.casefold() != canonical_skill.casefold()
                and fallback_skill.casefold() in selected_skill_names
                and canonical_agent not in fallback_agents
            ):
                fallback_agents.append(canonical_agent)
        subtasks.append(
            {
                "id": task_id.strip(),
                "task": task_description.strip(),
                "skill": canonical_skill,
                "fallback_agents": fallback_agents,
                "depends_on": dependencies,
            }
        )
        seen_ids.add(task_id.strip())
    return subtasks


def _agent_name_for_skill(skill_name: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", skill_name.strip().casefold()).strip("_")
