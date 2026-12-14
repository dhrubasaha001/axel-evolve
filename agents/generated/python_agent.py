import ollama

SKILL_NAME = 'Python'
MODEL = "llama3"


def run(task, skill_content):
    """
    Execute a task using this agent's assigned skill.
    """

    if not task or not task.strip():
        raise ValueError("Task cannot be empty.")

    if not skill_content or not skill_content.strip():
        raise ValueError(f"Skill instructions missing for {SKILL_NAME}.")

    system_prompt = f"""
        You are a specialized AI agent.

        Your assigned skill: {SKILL_NAME}

        Follow the provided skill instructions carefully.
        Use them to complete the user's task.

        Provide a clear, accurate and structured response.
        If you cannot complete the task, explain why.
    """

    response = ollama.chat(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": system_prompt + "\n\nSkill Instructions:\n" + skill_content
            },
            {
                "role": "user",
                "content": task
            }
        ]
    )

    return response["message"]["content"]
