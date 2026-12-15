from unittest.mock import Mock, patch

import main
import pytest
from agents.confidenceevaluator import ConfidenceEvaluation, evaluate_output


@patch("main.run_agent", return_value="Generated answer")
@patch("main.evaluate_output")
@patch("main.load_agent")
@patch("main.load_skill", return_value="# Python instructions")
@patch("main.check_agent", return_value=True)
def test_execute_assigned_tasks_runs_available_agent(
    check_agent_mock: Mock,
    load_skill_mock: Mock,
    load_agent_mock: Mock,
    evaluate_output_mock: Mock,
    run_agent_mock: Mock,
) -> None:
    load_agent_mock.return_value = Mock()
    evaluate_output_mock.return_value = ConfidenceEvaluation(
        confidence=90,
        assessment="Relevant and complete.",
    )

    executions = main.execute_assigned_tasks("Write a Python function", ["Python"])

    assert executions == [("Python", "Generated answer")]
    check_agent_mock.assert_called_once()
    load_skill_mock.assert_called_once_with("Python")
    load_agent_mock.assert_called_once_with("python")
    run_agent_mock.assert_called_once()
    evaluate_output_mock.assert_called_once_with(
        "Write a Python function",
        "Generated answer",
    )


@patch("main.run_agent")
@patch("main.load_agent")
@patch("main.load_skill", return_value="# Missing instructions")
@patch("main.check_agent", return_value=False)
def test_execute_assigned_tasks_skips_unavailable_agent(
    check_agent_mock: Mock,
    load_skill_mock: Mock,
    load_agent_mock: Mock,
    run_agent_mock: Mock,
) -> None:
    executions = main.execute_assigned_tasks("Write a Python function", ["Python"])

    assert executions == []
    check_agent_mock.assert_called_once()
    load_skill_mock.assert_not_called()
    load_agent_mock.assert_not_called()
    run_agent_mock.assert_not_called()


def test_low_confidence_output_is_accepted_when_feedback_is_positive(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with (
        patch("main.check_agent", return_value=True),
        patch("main.load_skill", return_value="# Python instructions"),
        patch("main.load_agent", return_value=Mock()),
        patch("main.run_agent", return_value="Generated answer"),
        patch(
            "main.evaluate_output",
            return_value=ConfidenceEvaluation(60, "Needs verification."),
        ),
        patch("builtins.input", return_value="yes") as input_mock,
    ):
        main.execute_assigned_tasks("Write a Python function", ["Python"])

    input_mock.assert_called_once()
    assert "Output accepted based on your feedback." in str(capsys.readouterr().out)


def test_low_confidence_output_acknowledges_negative_feedback(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with (
        patch("main.check_agent", return_value=True),
        patch("main.load_skill", return_value="# Python instructions"),
        patch("main.load_agent", return_value=Mock()),
        patch("main.run_agent", return_value="Generated answer"),
        patch(
            "main.evaluate_output",
            return_value=ConfidenceEvaluation(60, "Needs verification."),
        ),
        patch("builtins.input", return_value="no") as input_mock,
    ):
        main.execute_assigned_tasks("Write a Python function", ["Python"])

    input_mock.assert_called_once()
    assert "Sorry the output wasn't satisfactory." in str(capsys.readouterr().out)


@patch("agents.confidenceevaluator.ollama.chat")
def test_evaluate_output_parses_valid_evaluation(chat_mock: Mock) -> None:
    chat_mock.return_value = {
        "message": {
            "content": '{"confidence": 82, "assessment": "Mostly complete."}'
        }
    }

    evaluation = evaluate_output("Summarize this", "A summary.")

    assert evaluation == ConfidenceEvaluation(
        confidence=82,
        assessment="Mostly complete.",
    )


@patch("agents.confidenceevaluator.ollama.chat")
def test_evaluate_output_rejects_out_of_range_score(chat_mock: Mock) -> None:
    chat_mock.return_value = {
        "message": {"content": '{"confidence": 101, "assessment": "Excellent."}'}
    }

    try:
        evaluate_output("Summarize this", "A summary.")
    except ValueError as error:
        assert str(error) == "Confidence evaluator score must be an integer from 0 to 100."
    else:
        raise AssertionError("Expected invalid evaluator score to be rejected.")
