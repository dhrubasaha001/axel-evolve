from agents.taskanalyzer import Subtask, analyze_task
from skills.skillregister import (
    acquire_skill,
    check_skills,
    list_available_skills,
    load_skill,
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


LOW_CONFIDENCE_THRESHOLD = 70
MAX_AGENT_ATTEMPTS = 5


def execute_assigned_tasks(
    prompt: str,
    subtasks: list[Subtask],
    required_skills: list[str],
) -> list[dict[str, str]]:
    """Run planned subtasks with retries and analyzer-approved fallbacks."""
    completed_results: list[dict[str, str]] = []
    skills_by_agent: dict[str, str] = {}
    for skill in required_skills:
        agent_name = agent_name_for_skill(skill)
        if agent_name is not None:
            skills_by_agent[agent_name] = skill
    results_by_id: dict[str, dict[str, str]] = {}

    for subtask in subtasks:
        task_id = str(subtask["id"])
        skill = str(subtask["skill"])
        primary_agent = agent_name_for_skill(skill)
        if primary_agent is None:
            print(f"\nInvalid skill for subtask '{task_id}'; task not executed.")
            continue

        dependencies = subtask["depends_on"]
        dependency_results = [
            results_by_id[dependency]
            for dependency in dependencies
            if isinstance(dependency, str) and dependency in results_by_id
        ]
        task_description = (
            f"Overall user request:\n{prompt}\n\n"
            f"Assigned subtask:\n{subtask['task']}"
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
                agent = load_agent(agent_name)
                output = (
                    run_agent(agent, task_description, skill_content)
                    if agent is not None
                    else None
                )
                if isinstance(output, str) and output.strip():
                    successful_result = {
                        "id": task_id,
                        "task": task_description,
                        "skill": skill,
                        "agent": agent_name,
                        "output": output.strip(),
                    }
                    break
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
        print(
            f"\nSubtask output from '{successful_result['agent']}' "
            f"({successful_result['skill']}):"
        )
        print(successful_result["output"])

    return completed_results


def report_confidence(task: str, output: str) -> None:
    """Display the final confidence and ask for feedback when it is low."""
    try:
        evaluation = evaluate_output(task, output)
    except ValueError as error:
        print(f"\nConfidence evaluation unavailable: {error}")
        return

    print(f"\nConfidence evaluation: {evaluation.confidence}/100")
    print(evaluation.assessment)
    if evaluation.confidence < LOW_CONFIDENCE_THRESHOLD:
        while True:
            feedback = input("\nWas this output acceptable? (yes/no): ").strip().casefold()
            if feedback in {"yes", "y"}:
                print("Output accepted based on your feedback.")
                return
            if feedback in {"no", "n"}:
                print("Feedback noted. Sorry the output wasn't satisfactory.")
                return
            print("Please answer yes or no.")


def main() -> None:
    prompt = input("Enter your prompt: ")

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
    for skill in skills_to_acquire:
        print(f"\nSkill '{skill}' is missing; starting documentation acquisition.")
        if acquire_skill(skill):
            acquired_any_skill = True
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

    subtasks = result["subtasks"]
    completed_results = execute_assigned_tasks(prompt, subtasks, required_skills)
    if not completed_results:
        print("\nNo subtasks completed successfully; there is no response to combine.")
        return

    combined_output = combine_responses(prompt, subtasks, completed_results)
    print("\nCombined response:")
    print(combined_output)
    report_confidence(prompt, combined_output)


if __name__ == "__main__":
    main()
