from collections.abc import Callable
from typing import Any

import httpx
import ollama

from agents.taskanalyzer import Subtask, analyze_task
from skills.skillregister import (
    acquire_skill,
    check_skills,
    list_available_skills,
    load_skill,
    refine_skill,
)
from agents.agentgenerator import (
    agent_path_for_skill,
    check_agent,
    generate_agents,
    list_available_agents,
)
from agents.agentrunner import agent_name_for_skill, load_agent, run_agent
from agents.confidenceevaluator import evaluate_output
from agents.responsecombiner import combine_responses
from agents.runtime import usable_output


LOW_CONFIDENCE_THRESHOLD = 70
MAX_AGENT_ATTEMPTS = 5
MAX_FEEDBACK_RERUNS = 5
ProgressCallback = Callable[[dict[str, Any]], None]


def execute_assigned_tasks(
    prompt: str,
    subtasks: list[Subtask],
    required_skills: list[str],
    feedback: str = "",
    progress_callback: ProgressCallback | None = None,
    resume_results: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Run planned subtasks with retries and analyzer-approved fallbacks."""
    completed_results = list(resume_results or [])
    skills_by_agent: dict[str, str] = {}
    for skill in required_skills:
        agent_name = agent_name_for_skill(skill)
        if agent_name is not None:
            skills_by_agent[agent_name] = skill
    results_by_id = {item["id"]: item for item in completed_results}

    for subtask in subtasks:
        task_id = str(subtask["id"])
        if task_id in results_by_id:
            continue
        skill = str(subtask["skill"])
        primary_agent = agent_name_for_skill(skill)
        if progress_callback is not None:
            progress_callback(
                {
                    "event": "subtask_started",
                    "current_task": subtask["task"],
                    "active_subtask_id": task_id,
                    "assigned_agent": primary_agent,
                }
            )
        if primary_agent is None:
            print(f"\nInvalid skill for subtask '{task_id}'; task not executed.")
            continue

        dependencies = subtask["depends_on"]
        missing = [key for key in dependencies if key not in results_by_id]
        if missing:
            print(f"Skipping {task_id}: missing prerequisites {missing}")
            if progress_callback is not None:
                progress_callback({"event": "subtask_blocked", "id": task_id, "missing": missing})
            continue
        dependency_results = [
            results_by_id[dependency]
            for dependency in dependencies
        ]
        task_description = (
            f"Overall user request:\n{prompt}\n\n"
            f"Assigned subtask:\n{subtask['task']}"
        )
        if feedback.strip():
            task_description += (
                "\n\nUser feedback on the previous answer. Apply it while completing "
                f"this subtask:\n{feedback.strip()}"
            )
        if dependency_results:
            dependency_context = "\n\nResults from prerequisite subtasks:\n" + "\n".join(
                f"- {result['id']}: {result['output']}"
                for result in dependency_results
            )
            task_description += dependency_context

        candidate_agents = [primary_agent]
        candidate_agents.extend(
            agent
            for agent in subtask["fallback_agents"]
            if agent not in candidate_agents
        )

        successful_result: dict[str, str] | None = None
        attempts = 0
        for agent_name in candidate_agents:
            agent_skill = skills_by_agent.get(agent_name)
            if agent_skill is None:
                print(f"\nNo selected skill is associated with fallback '{agent_name}'.")
                continue

            agent_file_path = agent_path_for_skill(agent_skill)
            if agent_file_path is None or not check_agent(agent_file_path):
                print(f"\nAgent '{agent_name}' is not available; trying next candidate.")
                continue

            skill_content = load_skill(agent_skill)
            if not isinstance(skill_content, str) or not skill_content.strip():
                print(f"\nSkill instructions for '{agent_skill}' could not be loaded.")
                continue

            print(
                f"\nAssigning subtask '{task_id}' to '{agent_name}' "
                f"(skill: {agent_skill})."
            )
            for attempt in range(1, MAX_AGENT_ATTEMPTS + 1):
                if progress_callback is not None:
                    progress_callback(
                        {
                            "event": "attempt",
                            "current_task": subtask["task"],
                            "active_subtask_id": task_id,
                            "assigned_agent": agent_name,
                            "retry_count": attempts,
                        }
                    )
                agent = load_agent(agent_name)
                attempt_task = task_description
                if attempt > 1:
                    attempt_task += (
                        "\n\nThe previous attempt produced no usable answer. "
                        "Try a different approach and check the requested deliverable. "
                        "Report failure honestly if you cannot complete it."
                    )
                output = (
                    run_agent(agent, attempt_task, skill_content)
                    if agent is not None
                    else None
                )
                attempts += 1
                if usable_output(output):
                    successful_result = {
                        "id": task_id,
                        "task": task_description,
                        "skill": agent_skill,
                        "requested_skill": skill,
                        "agent": agent_name,
                        "output": output.strip(),
                    }
                    break
                if progress_callback is not None:
                    progress_callback(
                        {
                            "event": "attempt",
                            "current_task": subtask["task"],
                            "active_subtask_id": task_id,
                            "assigned_agent": agent_name,
                            "retry_count": max(attempts - 1, 0),
                        }
                    )
                print(
                    f"Agent '{agent_name}' failed attempt "
                    f"{attempt}/{MAX_AGENT_ATTEMPTS}."
                )

            if successful_result is not None:
                break
            print(f"Agent '{agent_name}' exhausted its attempts.")

        if successful_result is None:
            print(
                f"Subtask '{task_id}' could not be completed by its primary "
                "agent or approved fallbacks."
            )
            continue

        completed_results.append(successful_result)
        results_by_id[task_id] = successful_result
        if progress_callback is not None:
            progress_callback(
                {
                    "event": "subtask_completed",
                    "current_task": subtask["task"],
                    "active_subtask_id": task_id,
                    "assigned_agent": successful_result["agent"],
                    "result": successful_result,
                }
            )
        print(
            f"\nSubtask output from '{successful_result['agent']}' "
            f"({successful_result['skill']}):"
        )
        print(successful_result["output"])

    return completed_results


def _combine_results(task, subtasks, results) -> str:
    output = combine_responses(task, subtasks, results)
    completed = {item["id"] for item in results}
    missing = [step["id"] for step in subtasks if step["id"] not in completed]
    if missing:
        return f"Partial result. Incomplete steps: {', '.join(missing)}\n\n{output}"
    return output


def run_feedback_loop(
    task: str,
    subtasks: list[Subtask],
    required_skills: list[str],
    completed_results: list[dict[str, str]],
    combined_output: str,
) -> str:
    """Refine used skills and rerun agents after negative user feedback."""
    current_results = completed_results
    current_output = combined_output

    for rerun_number in range(MAX_FEEDBACK_RERUNS + 1):
        try:
            evaluation = evaluate_output(task, current_output)
        except (ValueError, ConnectionError, httpx.TransportError, ollama.ResponseError) as error:
            print(f"\nConfidence evaluation unavailable: {error}")
            return current_output

        print(f"\nConfidence evaluation: {evaluation.confidence}/100")
        print(evaluation.assessment)
        if len(current_results) == len(subtasks) and evaluation.confidence >= LOW_CONFIDENCE_THRESHOLD:
            return current_output

        while True:
            response = input("\nWas this output acceptable? (yes/no): ").strip().casefold()
            if response in {"yes", "y"}:
                print("Output accepted based on your feedback.")
                return current_output
            if response in {"no", "n"}:
                break
            print("Please answer yes or no.")

        if rerun_number == MAX_FEEDBACK_RERUNS:
            print(
                f"Feedback rerun limit reached ({MAX_FEEDBACK_RERUNS}). "
                "Sorry the output wasn't satisfactory; showing the latest response."
            )
            return current_output

        while True:
            feedback = input("What should be improved? ").strip()
            if feedback:
                break
            print("Please provide at least one improvement.")

        skill_feedback: dict[str, list[str]] = {}
        for result in current_results:
            skill_feedback.setdefault(result["skill"], []).append(result["output"])
        for skill_name, outputs in skill_feedback.items():
            refine_skill(
                skill_name,
                task,
                feedback,
                "\n\n".join(outputs),
            )

        print(f"\nRerunning all subtasks with your feedback ({rerun_number + 1}/"
              f"{MAX_FEEDBACK_RERUNS})...")
        current_results = execute_assigned_tasks(
            task,
            subtasks,
            required_skills,
            feedback=feedback,
        )
        if not current_results:
            print(
                "No subtasks completed during the rerun. "
                "Keeping the previous response."
            )
            return current_output

        current_output = _combine_results(task, subtasks, current_results)
        print("\nRevised combined response:")
        print(current_output)

    return current_output


def _prepare_task(
    prompt: str,
    progress_callback: ProgressCallback | None = None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    available_skills = list_available_skills()
    available_agents = list_available_agents()
    result = analyze_task(prompt, available_skills, available_agents)
    if result is None:
        raise RuntimeError("Task analysis failed; cannot select skills or agents.")

    available_skill_names = {skill.casefold() for skill in available_skills}
    requested_missing_skills = result.get("missing_skills", [])
    skills_to_acquire = [
        skill
        for skill in result["required_skills"]
        if skill.casefold() not in available_skill_names
    ]
    if isinstance(requested_missing_skills, list):
        skills_to_acquire.extend(
            skill
            for skill in requested_missing_skills
            if isinstance(skill, str)
            and skill.strip()
            and skill.casefold() not in available_skill_names
            and skill not in skills_to_acquire
        )

    acquired_any_skill = False
    acquired_skills: list[str] = []
    for skill in skills_to_acquire:
        print(f"\nSkill '{skill}' is missing; starting documentation acquisition.")
        if acquire_skill(skill):
            acquired_any_skill = True
            acquired_skills.append(skill)
            if progress_callback is not None:
                progress_callback({"event": "skill_acquired", "skill": skill})
        else:
            print(f"Skill '{skill}' remains unavailable; related tasks may be skipped.")

    if acquired_any_skill:
        updated_skills = list_available_skills()
        newly_acquired_skills = [
            skill for skill in updated_skills if skill.casefold() not in available_skill_names
        ]
        if newly_acquired_skills:
            generate_agents(newly_acquired_skills)
        available_skills = updated_skills
        available_agents = list_available_agents()
        result = analyze_task(prompt, available_skills, available_agents)
        if result is None:
            raise RuntimeError(
                "Task analysis failed after acquiring new skills; "
                "cannot select agents."
            )

    required_skills = result["required_skills"]
    skills = check_skills(required_skills)
    if isinstance(skills, str):
        raise RuntimeError(skills)
    print("The Required Skills are: ", required_skills)
    for skill, is_available in skills.items():
        if is_available:
            print(f"Skill '{skill}' loaded.")
        else:
            print(f"Skill '{skill}' is not available.")

    print("Available skills selected for this task:", result.get("available_skills", []))
    print("Available agents selected for this task:", result.get("available_agents", []))

    available_skill_names = {skill.casefold() for skill in available_skills}
    skills_needing_agents = []
    for skill in required_skills:
        agent_file_path = agent_path_for_skill(skill)
        if (
            skill.casefold() in available_skill_names
            and agent_file_path is not None
            and not check_agent(agent_file_path)
        ):
            skills_needing_agents.append(skill)

    if skills_needing_agents:
        generate_agents(skills_needing_agents)
    else:
        print("No new agents needed; available agents will be reused.")

    for skill in required_skills:
        agent_file_path = agent_path_for_skill(skill)
        if agent_file_path is not None and check_agent(agent_file_path):
            print(f"Agent for '{skill}' exists.")
        else:
            print(f"Agent for '{skill}' is not available.")

    return result, required_skills, acquired_skills


def execute_task(
    prompt: str,
    feedback: str = "",
    previous_results: list[dict[str, str]] | None = None,
    progress_callback: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Prepare, execute, and evaluate one task without interactive input."""
    if not prompt.strip():
        raise ValueError("Task cannot be empty.")

    if feedback.strip() and previous_results:
        skill_feedback: dict[str, list[str]] = {}
        for result in previous_results:
            skill_feedback.setdefault(result["skill"], []).append(result["output"])
        for skill_name, outputs in skill_feedback.items():
            refine_skill(skill_name, prompt, feedback, "\n\n".join(outputs))

    result, required_skills, acquired_skills = _prepare_task(
        prompt,
        progress_callback,
    )
    subtasks = result["subtasks"]
    if progress_callback is not None:
        progress_callback(
            {
                "event": "plan_ready",
                "subtasks": subtasks,
                "required_skills": required_skills,
                "assigned_agents": sorted(
                    {
                        agent_name_for_skill(subtask["skill"])
                        for subtask in subtasks
                        if agent_name_for_skill(subtask["skill"]) is not None
                    }
                ),
                "acquired_skills": acquired_skills,
            }
        )

    completed_results = execute_assigned_tasks(
        prompt,
        subtasks,
        required_skills,
        feedback=feedback,
        progress_callback=progress_callback,
    )
    if not completed_results:
        raise RuntimeError("No subtasks completed successfully.")

    combined_output = _combine_results(prompt, subtasks, completed_results)
    if progress_callback is not None:
        progress_callback(
            {"event": "response_combined", "final_response": combined_output}
        )
    confidence: int | None = None
    assessment = ""
    try:
        evaluation = evaluate_output(prompt, combined_output)
        confidence = evaluation.confidence
        assessment = evaluation.assessment
    except (ValueError, ConnectionError, httpx.TransportError, ollama.ResponseError) as error:
        assessment = f"Confidence evaluation unavailable: {error}"

    if len(completed_results) < len(subtasks):
        if confidence is not None:
            confidence = min(confidence, LOW_CONFIDENCE_THRESHOLD - 1)
        assessment = "Some planned steps did not complete. " + assessment

    task_result = {
        "task": prompt,
        "subtasks": subtasks,
        "required_skills": required_skills,
        "acquired_skills": acquired_skills,
        "assigned_agents": sorted(
            {item["agent"] for item in completed_results}
        ),
        "results": completed_results,
        "final_response": combined_output,
        "confidence": confidence,
        "assessment": assessment,
    }
    if progress_callback is not None:
        progress_callback({"event": "execution_completed", **task_result})
    return task_result


def main() -> None:
    prompt = input("Enter your prompt: ")
    result, required_skills, _ = _prepare_task(prompt)
    subtasks = result["subtasks"]
    completed_results = execute_assigned_tasks(prompt, subtasks, required_skills)
    if not completed_results:
        print("\nNo subtasks completed successfully; there is no response to combine.")
        return

    combined_output = _combine_results(prompt, subtasks, completed_results)
    print("\nCombined response:")
    print(combined_output)
    run_feedback_loop(
        prompt,
        subtasks,
        required_skills,
        completed_results,
        combined_output,
    )


if __name__ == "__main__":
    main()
