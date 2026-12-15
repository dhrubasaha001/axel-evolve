from pathlib import Path
from unittest.mock import call, patch

import pytest

from skills.skillacquirer import (
    MAX_SKILL_ACQUISITION_ATTEMPTS,
    SkillDraft,
    _validate_public_https_url,
    acquire_skill,
    skill_directory_name,
)
from skills.skillregister import load_skill


def test_acquire_skill_retries_rejected_draft_then_writes_skill(
    tmp_path: Path,
) -> None:
    source_pages = {
        "https://docs.example.org/guide": "Verified documentation text."
    }
    drafts = [
        SkillDraft(False, "", "", "Insufficient detail."),
        SkillDraft(True, "A useful skill.", "Guidance " * 30, ""),
    ]
    with (
        patch(
            "skills.skillacquirer._discover_documentation_sources",
            return_value=list(source_pages),
        ) as discover_mock,
        patch(
            "skills.skillacquirer._fetch_documentation_page",
            return_value=(
                "https://docs.example.org/guide",
                "Verified documentation text.",
            ),
        ),
        patch("skills.skillacquirer._draft_skill", side_effect=drafts) as draft_mock,
    ):
        acquired = acquire_skill("Example Skill", tmp_path)

    skill_file = tmp_path / "Example Skill" / "SKILL.md"
    assert acquired
    assert skill_file.is_file()
    assert "https://docs.example.org/guide" in skill_file.read_text(encoding="utf-8")
    assert discover_mock.call_count == 2
    assert draft_mock.call_args_list[1] == call(
        "Example Skill",
        source_pages,
        "Insufficient detail.",
    )


def test_acquire_skill_stops_after_three_unsuccessful_attempts(tmp_path: Path) -> None:
    with patch(
        "skills.skillacquirer._discover_documentation_sources",
        return_value=[],
    ) as discover_mock:
        acquired = acquire_skill("Unavailable Skill", tmp_path)

    assert acquired is False
    assert discover_mock.call_count == MAX_SKILL_ACQUISITION_ATTEMPTS
    assert not (tmp_path / "Unavailable Skill").exists()


def test_skill_directory_name_encodes_path_separators() -> None:
    directory_name = skill_directory_name("../Example/Skill")

    assert "/" not in directory_name
    assert "\\" not in directory_name
    assert directory_name != ".."


@pytest.mark.parametrize(
    "url",
    [
        "http://docs.example.org/",
        "https://127.0.0.1/",
        "https://user:pass@docs.example.org/",
        "https://docs.example.org:8443/",
    ],
)
def test_validate_public_https_url_rejects_unsafe_urls(url: str) -> None:
    with pytest.raises(ValueError):
        _validate_public_https_url(url)


def test_load_skill_returns_none_for_missing_skill(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    assert load_skill("Missing Skill") is None
