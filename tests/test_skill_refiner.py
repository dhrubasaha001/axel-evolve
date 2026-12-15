import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from skills.skillrefiner import (
    REFINEMENTS_HEADING,
    SkillRefinementError,
    refine_skill_document,
)
from skills.skillregister import refine_skill


@patch("skills.skillrefiner.ollama.chat")
def test_refine_skill_document_preserves_base_and_replaces_learned_guidance(
    chat_mock: Mock,
) -> None:
    chat_mock.return_value = {
        "message": {
            "content": json.dumps(
                {
                    "status": "success",
                    "refinements": "Validate assumptions before presenting a final result.",
                }
            )
        }
    }
    current_content = (
        "---\nname: Python\n---\n\n"
        "# Core Python rules\nKeep existing safety checks.\n\n"
        f"{REFINEMENTS_HEADING}\nUse clear examples."
    )

    refined = refine_skill_document(
        "Python",
        current_content,
        "Write a parser",
        "Include edge cases and show tests.",
        "Parser code.",
    )

    assert refined.startswith("---\nname: Python\n---")
    assert "Keep existing safety checks." in refined
    assert refined.count(REFINEMENTS_HEADING) == 1
    assert "Validate assumptions before presenting a final result." in refined
    user_payload = json.loads(chat_mock.call_args.kwargs["messages"][1]["content"])
    assert user_payload["existing_learned_refinements"] == "Use clear examples."


@patch("skills.skillregister.refine_skill_document")
def test_refine_skill_persists_refined_instructions(
    refine_mock: Mock,
    tmp_path: Path,
) -> None:
    skill_file = tmp_path / "Python" / "SKILL.md"
    skill_file.parent.mkdir()
    skill_file.write_text("# Existing guidance\n", encoding="utf-8")
    refine_mock.return_value = (
        "# Existing guidance\n\n## Learned Refinements\nAdd focused tests.\n"
    )

    updated = refine_skill(
        "Python",
        "Write a parser",
        "Include focused tests.",
        "Parser code.",
        skills_directory=tmp_path,
    )

    assert updated
    assert skill_file.read_text(encoding="utf-8").endswith("Add focused tests.\n")
    refine_mock.assert_called_once_with(
        "Python",
        "# Existing guidance\n",
        "Write a parser",
        "Include focused tests.",
        "Parser code.",
    )


@patch("skills.skillrefiner.ollama.chat")
def test_refine_skill_document_rejects_empty_refinements(chat_mock: Mock) -> None:
    chat_mock.return_value = {
        "message": {
            "content": json.dumps({"status": "success", "refinements": "too short"})
        }
    }

    with pytest.raises(SkillRefinementError, match="insufficient reusable guidance"):
        refine_skill_document(
            "Python",
            "# Existing",
            "Write code",
            "Be more careful.",
            "Output",
        )
