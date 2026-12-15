from agents.taskanalyzer import analyze_task
from skills.skillregister import check_skills, list_available_skills, load_skill
from agents.agentgenerator import (
    agent_path_for_skill,
    check_agent,
    generate_agents,
    list_available_agents,
)
from agents.agentrunner import agent_name_for_skill, load_agent, run_agent
from agents.confidenceevaluator import evaluate_output


LOW_CONFIDENCE_THRESHOLD = 70


def execute_assigned_tasks(prompt: str, required_skills: list[str]) -> list[tuple[str, str]]:
    """Assign the task to each required skill's agent and collect its output."""
    executions: list[tuple[str, str]] = []

    for skill in required_skills:
        agent_name = agent_name_for_skill(skill)
        agent_file_path = agent_path_for_skill(skill)
        if agent_name is None or agent_file_path is None or not check_agent(agent_file_path):
            print(f"\nAgent for '{skill}' is not available; task not executed.")
            continue

        skill_content = load_skill(skill)
        if not isinstance(skill_content, str) or not skill_content.strip():
            print(f"\nSkill instructions for '{skill}' could not be loaded; task not executed.")
            continue

        agent = load_agent(agent_name)
        if agent is None:
            print(f"\nAgent '{agent_name}' could not be loaded.")
            continue

        print(f"\nRunning agent '{agent_name}' for skill '{skill}'...")
        output = run_agent(agent, prompt, skill_content)
        if output is None:
            continue

        executions.append((skill, output))
        print(f"\nOutput from '{agent_name}' ({skill}):")
        print(output)
        try:
            evaluation = evaluate_output(prompt, output)
        except ValueError as error:
            print(f"\nConfidence evaluation unavailable: {error}")
        else:
            print(
                f"\nConfidence evaluation ({skill}): "
                f"{evaluation.confidence}/100"
            )
            print(evaluation.assessment)
            if evaluation.confidence < LOW_CONFIDENCE_THRESHOLD:
                while True:
                    feedback = input(
                        "\nWas this output acceptable? (yes/no): "
                    ).strip().casefold()
                    if feedback in {"yes", "y"}:
                        print("Output accepted based on your feedback.")
                        break
                    if feedback in {"no", "n"}:
                        print("Feedback noted. Sorry the output wasn't satisfactory.")
                        break
                    print("Please answer yes or no.")

    return executions


def main() -> None:
    prompt = input("Enter your prompt: ")

    available_skills = list_available_skills()
    available_agents = list_available_agents()
    result = analyze_task(prompt, available_skills, available_agents)
    if result is None:
        raise RuntimeError("Task analysis failed; cannot select skills or agents.")

    required_skills = result["required_skills"]
    skills = check_skills(required_skills)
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

    execute_assigned_tasks(prompt, required_skills)


if __name__ == "__main__":
    main()
