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
            "requested_skill": "Python",
            "agent": "python",
            "output": "Generated answer",
        }
    ]
    check_agent_mock.assert_called_once()
    load_skill_mock.assert_called_once_with("Python")
    load_agent_mock.assert_called_once_with("python")
    run_agent_mock.assert_called_once()


@patch("main.run_agent", return_value="Revised answer")
@patch("main.load_agent", return_value=Mock())
@patch("main.load_skill", return_value="# Python instructions")
@patch("main.check_agent", return_value=True)
def test_execute_assigned_tasks_passes_feedback_to_agent(
    check_agent_mock: Mock,
    load_skill_mock: Mock,
    load_agent_mock: Mock,
    run_agent_mock: Mock,
) -> None:
    feedback = "Handle malformed input explicitly."

    main.execute_assigned_tasks(
        "Write a parser",
        [_subtask()],
        ["Python"],
        feedback=feedback,
    )

    agent_task = run_agent_mock.call_args.args[1]
    assert feedback in agent_task


@patch("main.run_agent", side_effect=[None, "Recovered answer"])
@patch("main.load_agent", return_value=Mock())
@patch("main.load_skill", return_value="# Python instructions")
@patch("main.check_agent", return_value=True)
def test_execute_assigned_tasks_reports_retry_progress(
    check_agent_mock: Mock,
    load_skill_mock: Mock,
    load_agent_mock: Mock,
    run_agent_mock: Mock,
) -> None:
    events: list[dict[str, object]] = []

    main.execute_assigned_tasks(
        "Write a Python function",
        [_subtask()],
        ["Python"],
        progress_callback=events.append,
    )

    retries = [
        event["retry_count"]
        for event in events
        if event["event"] == "attempt"
    ]
    assert retries == [0, 0, 1]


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
    assert results[0]["skill"] == "Data Analysis"
    assert results[0]["requested_skill"] == "Python"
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


def test_feedback_loop_refines_skills_and_reruns_with_feedback() -> None:
    initial_results = [
        {
            "id": "step_1",
            "task": "Initial task",
            "skill": "Python",
            "requested_skill": "Python",
            "agent": "python",
            "output": "Initial answer",
        }
    ]
    revised_results = [
        {
            "id": "step_1",
            "task": "Revised task",
            "skill": "Python",
            "requested_skill": "Python",
            "agent": "python",
            "output": "Revised answer",
        }
    ]
    with (
        patch(
            "main.evaluate_output",
            side_effect=[
                ConfidenceEvaluation(60, "Needs improvement."),
                ConfidenceEvaluation(85, "Looks good."),
            ],
        ),
        patch("builtins.input", side_effect=["no", "Make the result more precise."]),
        patch("main.refine_skill", return_value=True) as refine_mock,
        patch("main.execute_assigned_tasks", return_value=revised_results) as execute_mock,
        patch("main.combine_responses", return_value="Revised combined answer"),
    ):
        final_output = main.run_feedback_loop(
            "Original task",
            [_subtask()],
            ["Python"],
            initial_results,
            "Initial combined answer",
        )

    assert final_output == "Revised combined answer"
    refine_mock.assert_called_once_with(
        "Python",
        "Original task",
        "Make the result more precise.",
        "Initial answer",
    )
    execute_mock.assert_called_once_with(
        "Original task",
        [_subtask()],
        ["Python"],
        feedback="Make the result more precise.",
    )


def test_feedback_loop_stops_after_configured_reruns(
    capsys: pytest.CaptureFixture[str],
) -> None:
    initial_results = [
        {
            "id": "step_1",
            "task": "Initial task",
            "skill": "Python",
            "agent": "python",
            "output": "Initial answer",
        }
    ]
    with (
        patch(
            "main.evaluate_output",
            return_value=ConfidenceEvaluation(60, "Needs improvement."),
        ),
        patch(
            "builtins.input",
            side_effect=["no", "Add examples."] * main.MAX_FEEDBACK_RERUNS
            + ["no"],
        ),
        patch("main.refine_skill", return_value=True),
        patch("main.execute_assigned_tasks", return_value=initial_results),
        patch("main.combine_responses", return_value="Latest response"),
    ):
        final_output = main.run_feedback_loop(
            "Original task",
            [_subtask()],
            ["Python"],
            initial_results,
            "Initial combined answer",
        )

    assert final_output == "Latest response"
    assert "Feedback rerun limit reached" in capsys.readouterr().out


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


@patch("agents.taskanalyzer.ollama.chat")
def test_analyze_task_keeps_missing_skill_for_acquisition(chat_mock: Mock) -> None:
    chat_mock.return_value = {
        "message": {
            "content": json.dumps(
                {
                    "required_skills": ["New Skill"],
                    "available_skills": [],
                    "missing_skills": ["New Skill"],
                    "subtasks": [
                        {
                            "id": "step_1",
                            "task": "Use the newly learned capability.",
                            "skill": "New Skill",
                            "fallback_agents": [],
                            "depends_on": [],
                        }
                    ],
                }
            )
        }
    }

    result = analyze_task("Use a new skill", [], [])

    assert result is not None
    assert result["missing_skills"] == ["New Skill"]
    assert result["subtasks"][0]["skill"] == "New Skill"


def test_main_acquires_skill_then_reanalyzes_and_executes() -> None:
    initial_plan = {
        "required_skills": ["New Skill"],
        "available_skills": [],
        "missing_skills": ["New Skill"],
        "subtasks": [_subtask(skill="New Skill")],
    }
    acquired_plan = {
        "required_skills": ["New Skill"],
        "available_skills": ["New Skill"],
        "missing_skills": [],
        "subtasks": [_subtask(skill="New Skill")],
    }
    with (
        patch("builtins.input", return_value="Do something new"),
        patch(
            "main.list_available_skills",
            side_effect=[["Python"], ["Python", "New Skill"]],
        ),
        patch(
            "main.list_available_agents",
            side_effect=[["python"], ["python", "new_skill"]],
        ),
        patch("main.analyze_task", side_effect=[initial_plan, acquired_plan]) as analyze_mock,
        patch("main.acquire_skill", return_value=True) as acquire_mock,
        patch("main.generate_agents") as generate_agents_mock,
        patch("main.agent_path_for_skill", return_value=object()),
        patch("main.check_agent", return_value=True),
        patch("main.check_skills", return_value={"New Skill": True}),
        patch(
            "main.execute_assigned_tasks",
            return_value=[
                {
                    "id": "step_1",
                    "task": "Do something new",
                    "skill": "New Skill",
                    "agent": "new_skill",
                    "output": "Completed.",
                }
            ],
        ) as execute_mock,
        patch("main.combine_responses", return_value="Combined response"),
        patch("main.run_feedback_loop") as feedback_loop_mock,
    ):
        main.main()

    acquire_mock.assert_called_once_with("New Skill")
    generate_agents_mock.assert_called_once_with(["New Skill"])
    assert analyze_mock.call_count == 2
    execute_mock.assert_called_once()
    feedback_loop_mock.assert_called_once()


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
