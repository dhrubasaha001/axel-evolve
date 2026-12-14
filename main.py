from agents.taskanalyzer import analyze_task
from skills.skillregister import check_skills, list_available_skills, load_skill
from agents.agentgenerator import (
    agent_path_for_skill,
    check_agent,
    generate_agents,
    list_available_agents,
)

# Main File
prompt=input("Enter your prompt: ")

# Analyze the task against the available skills and agents
available_skills = list_available_skills()
available_agents = list_available_agents()
result = analyze_task(prompt, available_skills, available_agents)
if result is None:
    raise RuntimeError("Task analysis failed; cannot select skills or agents.")

required_skills = result["required_skills"]
skills = check_skills(result['required_skills'])
print("The Required Skills are: ", required_skills)
for skill, is_available in skills.items():
    if is_available:
        load_skill(skill)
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
print("Agent availability checked for the required skills.")
