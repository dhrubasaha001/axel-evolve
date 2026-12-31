from pathlib import Path
import re
from textwrap import dedent


def agent_path_for_skill(skill):
    skill_name = skill.strip()
    agent_name = re.sub(
        r"[^a-z0-9_]+",
        "_",
        skill_name.casefold()
    ).strip("_")

    if not agent_name:
        return None

    return Path("./agents/generated/") / f"{agent_name}_agent.py"


def check_agent(agent_file_path):
    return agent_file_path.exists()


def list_available_agents():
    generated_agents_path = Path("./agents/generated/")
    if not generated_agents_path.exists():
        return []

    return sorted(
        agent_file.stem[:-len("_agent")]
        for agent_file in generated_agents_path.glob("*_agent.py")
        if agent_file.is_file()
    )


def generate_agents(required_skills):
    generated_agents_path = Path("./agents/generated/")
    generated_agents_path.mkdir(parents=True, exist_ok=True)

    for skill in required_skills:
        skill_name = skill.strip()
        agent_file_path = agent_path_for_skill(skill_name)
        if agent_file_path is None:
            print(f"Skipping invalid skill: {skill!r}")
            continue

        if check_agent(agent_file_path):
            print(f"Agent already exists at: {agent_file_path}; skipping.")
            continue

        agent_code = dedent(f'''
            from agents.runtime import run_skill

            SKILL_NAME = {skill_name!r}


            def run(task, skill_content):
                return run_skill(SKILL_NAME, task, skill_content)
            ''')

        agent_file_path.write_text(agent_code, encoding="utf-8")

        print(
            f"Generated agent for skill '{skill_name}' "
            f"at: {agent_file_path}"
        )
