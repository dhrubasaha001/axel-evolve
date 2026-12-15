import tempfile
from pathlib import Path

import ollama

from skills.skillacquirer import acquire_skill
from skills.skillrefiner import SkillRefinementError, refine_skill_document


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


def skill_file_for_name(
    skill_name: str,
    skills_directory: Path = Path("./skills"),
) -> Path | None:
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

    return next(
        (
            file
            for file in skill_directory.iterdir()
            if file.is_file() and file.name.casefold() in {"skill.md", "skills.md"}
        ),
        None,
    )


def refine_skill(
    skill_name: str,
    task: str,
    feedback: str,
    agent_output: str,
    skills_directory: Path = Path("./skills"),
) -> bool:
    """Persist reusable user feedback while retaining the original skill text."""
    skill_file = skill_file_for_name(skill_name, skills_directory)
    if skill_file is None:
        print(f"Cannot refine '{skill_name}': its skill file is unavailable.")
        return False

    try:
        current_content = skill_file.read_text(encoding="utf-8")
        refined_content = refine_skill_document(
            skill_name,
            current_content,
            task,
            feedback,
            agent_output,
        )
    except (
        OSError,
        SkillRefinementError,
        ollama.RequestError,
        ollama.ResponseError,
        ConnectionError,
    ) as error:
        print(f"Could not refine skill '{skill_name}': {error}")
        return False

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=skill_file.parent,
            prefix=f".{skill_file.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_file.write(refined_content)
            temporary_path = Path(temporary_file.name)
        temporary_path.replace(skill_file)
    except OSError as error:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass
        print(f"Could not persist refinement for '{skill_name}': {error}")
        return False

    print(f"Updated persistent instructions for skill '{skill_name}'.")
    return True


def load_skill(skill_name: str) -> str | None:
    file_path = skill_file_for_name(skill_name)
    if file_path is None:
        return None

    with file_path.open("r", encoding="utf-8") as skill_file:
        return skill_file.read()
