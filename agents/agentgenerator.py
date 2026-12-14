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
            import ollama

            SKILL_NAME = {skill_name!r}
            MODEL = "llama3"


            def run(task, skill_content):
                """
                Execute a task using this agent's assigned skill.
                """

                if not task or not task.strip():
                    raise ValueError("Task cannot be empty.")

                if not skill_content or not skill_content.strip():
                    raise ValueError(f"Skill instructions missing for {{SKILL_NAME}}.")

                system_prompt = f"""
                    You are a specialized AI agent.

                    Your assigned skill: {{SKILL_NAME}}

                    Follow the provided skill instructions carefully.
                    Use them to complete the user's task.

                    Provide a clear, accurate and structured response.
                    If you cannot complete the task, explain why.
                """

                response = ollama.chat(
                    model=MODEL,
                    messages=[
                        {{
                            "role": "system",
                            "content": system_prompt + "\\n\\nSkill Instructions:\\n" + skill_content
                        }},
                        {{
                            "role": "user",
                            "content": task
                        }}
                    ]
                )

                return response["message"]["content"]
            ''')

        agent_file_path.write_text(agent_code, encoding="utf-8")

        print(
            f"Generated agent for skill '{skill_name}' "
            f"at: {agent_file_path}"
        )
