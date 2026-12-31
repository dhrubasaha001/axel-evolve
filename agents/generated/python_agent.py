from agents.runtime import run_skill

SKILL_NAME = 'Python'


def run(task, skill_content):
    return run_skill(SKILL_NAME, task, skill_content)
