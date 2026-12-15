from pathlib import Path

from skills.skillacquirer import acquire_skill


def list_available_skills() -> list[str]:
    skills_directory = Path("./skills")
    if not skills_directory.exists():
        return []

    return sorted(
        directory.name
        for directory in skills_directory.iterdir()
        if directory.is_dir()
        and any(
            file.is_file() and file.name.casefold() in {"skill.md", "skills.md"}
            for file in directory.iterdir()
        )
    )


def check_skills(required_skills: list[str]) -> dict[str, bool] | str:
    file_path = Path("./skills/")
    if not file_path.exists():
        return "Skills directory does not exist."

    skill_directories = {
        directory.name.casefold(): directory
        for directory in file_path.iterdir()
        if directory.is_dir()
    }
    return {
        skill.strip().capitalize(): (
            skill_directories.get(skill.strip().casefold(), Path()) / "skills.md"
        ).exists()
        or (
            skill_directories.get(skill.strip().casefold(), Path()) / "skill.md"
        ).exists()
        for skill in required_skills
    }

def load_skill(skill_name: str) -> str | None:
    skills_directory = Path("./skills")
    skill_directory = next(
        (
            directory
            for directory in skills_directory.iterdir()
            if directory.is_dir()
            and directory.name.casefold() == skill_name.strip().casefold()
        ),
        None,
    ) if skills_directory.exists() else None
    if skill_directory is None:
        return None
    file_path = next(
        (
            file
            for file in skill_directory.iterdir()
            if file.is_file() and file.name.casefold() in {"skill.md", "skills.md"}
        ),
        None,
    )
    if file_path is None:
        return None

    with file_path.open("r", encoding="utf-8") as skill_file:
        return skill_file.read()
