import ollama
import json

def analyze_task(prompt, available_skills, available_agents):
    try:
        response = ollama.chat(
            model="llama3",
            messages=[
                    {
                    "role": "system",
                    "content": """
                    You are the Axel Evolve task analyzer. Analyze the task and compare its
                    requirements with the available skill instructions and agent modules
                    supplied in the user message.

                    Prefer the available skills and agents that are sufficient for this
                    task. Do not recommend creating an agent when an available agent and
                    its skill instructions already cover the task. Identify only the
                    missing capabilities when the available resources are insufficient.
                    Use exact names from the supplied inventories for available_skills
                    and available_agents. required_skills must include every selected
                    available skill and every missing skill; it must not be empty when
                    either of those lists is non-empty.

                    Return valid JSON only, matching this object shape:
                    {
                        "task_analysis": "...",
                        "complexity_level": "high/medium/low",
                        "potential_challenges": "...",
                        "required_skills": [],
                        "available_skills": [],
                        "available_agents": [],
                        "missing_skills": []
                    }
                    """,
                },{
                    "role": "user",
                    "content": json.dumps({
                        "task": prompt,
                        "available_skills": available_skills,
                        "available_agents": available_agents,
                    })
                    }
                ]
            )
        output = response["message"]["content"]
        output = output.strip()
        if output.startswith("Task_Analysis_Result:"):
            output = output.removeprefix("Task_Analysis_Result:").strip()
        output = json.loads(output)

        required_skills = output.get("required_skills", [])
        if not isinstance(required_skills, list):
            required_skills = []

        available_skill_lookup = {
            skill.casefold(): skill for skill in available_skills
        }
        selected_available_skills = output.get("available_skills", [])
        if not isinstance(selected_available_skills, list):
            selected_available_skills = []
        selected_available_skills = [
            available_skill_lookup[skill.casefold()]
            for skill in selected_available_skills
            if isinstance(skill, str) and skill.casefold() in available_skill_lookup
        ]

        missing_skills = output.get("missing_skills", [])
        if not isinstance(missing_skills, list):
            missing_skills = []

        normalized_required_skills = []
        seen_skills = set()
        for skill in required_skills + selected_available_skills + missing_skills:
            if isinstance(skill, str) and skill.strip():
                skill_name = skill.strip()
                skill_key = skill_name.casefold()
                if skill_key not in seen_skills:
                    normalized_required_skills.append(skill_name)
                    seen_skills.add(skill_key)
        output["required_skills"] = normalized_required_skills
        return output
    except Exception:
        print("Ollama is not running or there is an error in the code. Please check the Ollama installation and ensure that it is running properly.")
        return None
    