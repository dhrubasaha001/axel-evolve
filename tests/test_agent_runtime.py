import json
import runpy
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import main
from agents.agentgenerator import generate_agents
from agents.models import model_for
from agents.runtime import usable_output


@pytest.mark.parametrize("value", [None, "", "  ", "I cannot complete this task.", "Task failed."])
def test_failure_is_not_a_result(value):
    assert not usable_output(value)


def test_auto_creation_and_existing_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AXEL_SKILL_DATA_ANALYSIS_MODEL", "test-model")
    generate_agents(["Data Analysis"])
    path = tmp_path / "agents/generated/data_analysis_agent.py"
    run = runpy.run_path(str(path))["run"]
    with patch("agents.runtime.ollama.chat") as chat:
        for status, answer, expected in [
            ("failed", "Missing input", None),
            ("completed", "I cannot complete this task.", None),
            ("completed", "42", "42"),
        ]:
            chat.return_value = {"message": {"content": json.dumps(
                {"status": status, "output": answer}
            )}}
            assert run("Compute", "Instructions") == expected
            assert chat.call_args.kwargs["model"] == "test-model"
        chat.return_value = {"message": {"content": "bad json"}}
        with pytest.raises(ValueError):
            run("Compute", "Instructions")
    path.write_text("# customized")
    generate_agents(["Data Analysis"])
    assert path.read_text() == "# customized"


def test_dependency_failure_isolated(monkeypatch):
    monkeypatch.setattr(main, "MAX_AGENT_ATTEMPTS", 2)
    steps = [
        dict(id=key, task=key, skill="Python", depends_on=deps, fallback_agents=[])
        for key, deps in [("a", []), ("b", ["a"]), ("c", ["b"]), ("d", [])]
    ]
    events = []
    with (
        patch("main.load_skill", return_value="Instructions"),
        patch("main.check_agent", return_value=True),
        patch("main.load_agent", return_value=object()),
        patch("main.run_agent", side_effect=["I cannot complete this task.", None, "Done"]) as run,
        patch("main._prepare_task", return_value=({"subtasks": steps}, ["Python"], [])),
        patch("main.combine_responses", return_value="Summary"),
        patch("main.evaluate_output", return_value=SimpleNamespace(confidence=99, assessment="OK")),
    ):
        result = main.execute_task("Task", progress_callback=events.append)
    assert run.call_count == 3
    assert run.call_args_list[0] != run.call_args_list[1]
    assert [item["id"] for item in result["results"]] == ["d"]
    assert "Incomplete steps: a, b, c" in result["final_response"]
    assert result["confidence"] < main.LOW_CONFIDENCE_THRESHOLD
    assert [e["id"] for e in events if e["event"] == "subtask_blocked"] == ["b", "c"]


def test_local_routing():
    with patch.dict("os.environ", {}, clear=True), patch("agents.models.ollama.list") as listing:
        listing.return_value.models = [
            SimpleNamespace(model=name) for name in ("gemma2:9b", "qwen2.5-coder:latest")
        ]
        assert model_for("agent", "Python") == "qwen2.5-coder:latest"
        assert model_for("evaluator") == "gemma2:9b"
        listing.return_value.models = []
        assert model_for("agent", "Python") == "llama3"
        with patch.dict("os.environ", {"AXEL_MODEL": "base", "AXEL_AGENT_MODEL": "worker"}):
            assert model_for("planner") == "base"
            assert model_for("agent", "Python") == "worker"
