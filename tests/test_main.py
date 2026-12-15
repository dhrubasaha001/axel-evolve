import json
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import pytest

import main
from agents.confidenceevaluator import ConfidenceEvaluation
from agents.responsecombiner import combine_responses
from agents.taskanalyzer import Subtask, analyze_task


def _subtask(
    task_id: str = "step_1",
    task: str = "Implement the requested feature.",
    skill: str = "Python",
    fallbacks: list[str] | None = None,
    dependencies: list[str] | None = None,
) -> Subtask:
    return {
        "id": task_id,
        "task": task,
        "skill": skill,
        "fallback_agents": fallbacks or [],
        "depends_on": dependencies or [],
    }


@patch("main.run_agent", return_value="Generated answer")
@patch("main.load_agent", return_value=Mock())
@patch("main.load_skill", return_value="# Python instructions")
@patch("main.check_agent", return_value=True)
def test_execute_assigned_tasks_runs_available_agent(
    check_agent_mock: Mock,
    load_skill_mock: Mock,
    load_agent_mock: Mock,
    run_agent_mock: Mock,
) -> None:
    results = main.execute_assigned_tasks(
        "Write a Python function",
        [_subtask()],
        ["Python"],
    )

    assert results == [
        {
            "id": "step_1",
            "task": (
                "Overall user request:\nWrite a Python function\n\n"
                "Assigned subtask:\nImplement the requested feature."
            ),
            "skill": "Python",
            "agent": "python",
            "output": "Generated answer",
        }
    ]
    check_agent_mock.assert_called_once()
    load_skill_mock.assert_called_once_with("Python")
    load_agent_mock.assert_called_once_with("python")
    run_agent_mock.assert_called_once()


@patch("main.run_agent")
@patch("main.load_agent")
@patch("main.load_skill", return_value="# Python instructions")
@patch("main.check_agent", return_value=True)
def test_execute_assigned_tasks_retries_then_uses_approved_fallback(
    check_agent_mock: Mock,
    load_skill_mock: Mock,
    load_agent_mock: Mock,
    run_agent_mock: Mock,
) -> None:
    load_agent_mock.side_effect = [
        SimpleNamespace() for _ in range(main.MAX_AGENT_ATTEMPTS + 1)
    ]
    run_agent_mock.side_effect = [None] * main.MAX_AGENT_ATTEMPTS + ["Backup result"]

    results = main.execute_assigned_tasks(
        "Complete a combined task",
        [_subtask(fallbacks=["data_analysis"])],
        ["Python", "Data Analysis"],
    )

    assert len(results) == 1
    assert results[0]["agent"] == "data_analysis"
    assert results[0]["output"] == "Backup result"
    assert run_agent_mock.call_count == main.MAX_AGENT_ATTEMPTS + 1
    assert load_agent_mock.call_args_list == [
        call("python")
    ] * main.MAX_AGENT_ATTEMPTS + [call("data_analysis")]
    assert load_skill_mock.call_args_list == [call("Python"), call("Data Analysis")]


@patch("main.run_agent", return_value=None)
@patch("main.load_agent", return_value=Mock())
@patch("main.load_skill", return_value="# Python instructions")
@patch("main.check_agent", return_value=True)
def test_execute_assigned_tasks_keeps_partial_results_after_failure(
    check_agent_mock: Mock,
    load_skill_mock: Mock,
    load_agent_mock: Mock,
    run_agent_mock: Mock,
) -> None:
    run_agent_mock.side_effect = ["Completed", *([None] * main.MAX_AGENT_ATTEMPTS)]
    subtasks = [
        _subtask(),
        _subtask(
            task_id="step_2",
            task="Use the first result.",
            dependencies=["step_1"],
        ),
    ]

    results = main.execute_assigned_tasks(
        "Complete both steps",
        subtasks,
        ["Python"],
    )

    assert [result["id"] for result in results] == ["step_1"]
    second_task = run_agent_mock.call_args_list[1].args[1]
    assert "Completed" in second_task


def test_report_confidence_requests_feedback_for_low_score(capsys: pytest.CaptureFixture[str]) -> None:
    with (
        patch(
            "main.evaluate_output",
            return_value=ConfidenceEvaluation(60, "Needs verification."),
        ),
        patch("builtins.input", return_value="yes") as input_mock,
    ):
        main.report_confidence("Original task", "Combined answer")

    input_mock.assert_called_once()
    assert "Output accepted based on your feedback." in capsys.readouterr().out


def test_report_confidence_acknowledges_negative_feedback(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with (
        patch(
            "main.evaluate_output",
            return_value=ConfidenceEvaluation(60, "Needs verification."),
        ),
        patch("builtins.input", return_value="no") as input_mock,
    ):
        main.report_confidence("Original task", "Combined answer")

    input_mock.assert_called_once()
    assert "Sorry the output wasn't satisfactory." in capsys.readouterr().out


@patch("agents.taskanalyzer.ollama.chat")
def test_analyze_task_normalizes_plan_and_compatible_fallbacks(chat_mock: Mock) -> None:
    chat_mock.return_value = {
        "message": {
            "content": json.dumps(
                {
                    "required_skills": ["Python", "Data Analysis"],
                    "available_skills": ["python", "data analysis"],
                    "missing_skills": [],
                    "subtasks": [
                        {
                            "id": "step_1",
                            "task": "Prepare the data.",
                            "skill": "python",
                            "fallback_agents": ["data_analysis", "not_installed"],
                            "depends_on": [],
                        }
                    ],
                }
            )
        }
    }

    result = analyze_task(
        "Prepare and analyze data",
        ["Python", "Data Analysis"],
        ["python", "data_analysis"],
    )

    assert result is not None
    assert result["subtasks"][0]["skill"] == "Python"
    assert result["subtasks"][0]["fallback_agents"] == ["data_analysis"]


@patch("agents.taskanalyzer.ollama.chat")
def test_analyze_task_rejects_forward_dependencies(chat_mock: Mock) -> None:
    chat_mock.return_value = {
        "message": {
            "content": json.dumps(
                {
                    "required_skills": ["Python"],
                    "available_skills": ["Python"],
                    "missing_skills": [],
                    "subtasks": [
                        {
                            "id": "step_1",
                            "task": "Do work.",
                            "skill": "Python",
                            "fallback_agents": [],
                            "depends_on": ["step_2"],
                        }
                    ],
                }
            )
        }
    }

    result = analyze_task("Do work", ["Python"], ["python"])

    assert result is None


@patch("agents.responsecombiner.ollama.chat")
def test_combine_responses_mentions_incomplete_subtasks(chat_mock: Mock) -> None:
    chat_mock.return_value = {"message": {"content": "Partial combined answer."}}

    output = combine_responses(
        "Complete both steps",
        [
            _subtask(),
            _subtask(task_id="step_2", task="Finish the second step."),
        ],
        [{"id": "step_1", "task": "Implement.", "skill": "Python", "agent": "python", "output": "Done."}],
    )

    assert output == "Partial combined answer."
    call_payload = json.loads(chat_mock.call_args.kwargs["messages"][1]["content"])
    assert call_payload["incomplete_subtasks"] == [
        {"id": "step_2", "task": "Finish the second step."}
    ]
