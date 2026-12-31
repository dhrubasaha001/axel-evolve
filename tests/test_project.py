import json
import os
from unittest.mock import patch

import pytest

import project
from agents.checks import check, validate_files

CASES = [{"stdin": "4\n", "stdout": "8\n"}, {"stdin": "-3\n", "stdout": "-6\n"}]
GOOD = {"app.py": "from helper import double\nprint(double(int(input())))",
        "helper.py": "def double(n): return n * 2"}
BAD = {"app.py": "print(int(input()))"}
GOAL = "Double a signed integer"


@pytest.fixture(autouse=True)
def offline_model_selection(monkeypatch):
    monkeypatch.setattr(project, "model_for", lambda *args: "test-model")


def reply(files):
    return {"message": {"content": json.dumps(files)}}


def start(folder):
    project.save(folder, dict(goal=GOAL, cases=CASES, stage="planning", results=[], history=[]))


def plan():
    return ({"subtasks": [
        dict(id="design", skill="Python", task="Design", depends_on=[], fallback_agents=[]),
        dict(id="review", skill="Python", task="Review", depends_on=["design"], fallback_agents=[]),
    ]}, ["Python"], [])


def test_restart_and_repair(tmp_path):
    start(tmp_path)
    with (
        patch("project._prepare_task", return_value=plan()) as planner,
        patch("main.run_agent", side_effect=["contract", KeyboardInterrupt, "review"]) as agent,
        patch("project.ollama.chat", side_effect=[reply(BAD), reply(GOOD)]) as builder,
        patch("project.check", side_effect=[[{"error": "wrong output"}], []]) as verify,
    ):
        with pytest.raises(KeyboardInterrupt):
            project.run(tmp_path)
        assert not project.run(tmp_path, 1)
        assert "contract" in agent.call_args_list[2].args[1]
        assert not (tmp_path / "output").exists()
        assert project.run(tmp_path)
        assert "wrong output" in builder.call_args.kwargs["messages"][1]["content"]
        assert project.run(tmp_path)
        assert planner.call_count == 1
        assert verify.call_count == 2
        assert verify.call_args_list[0].args[1] == verify.call_args_list[1].args[1] == CASES
        assert (tmp_path / "output/helper.py").read_text() == GOOD["helper.py"]
        assert "helper.py" in project.recall(tmp_path.parent, GOAL)


@pytest.mark.parametrize("name", ["../oops.py", "C:/bad.py", "aux.py", "x.txt", "/etc/test.py"])
def test_reject_unsafe_files(name):
    with pytest.raises(ValueError):
        validate_files({**GOOD, name: "x"})


def test_docker_error_resumes_saved_candidate(tmp_path):
    start(tmp_path)
    with (
        patch("project._prepare_task", return_value=plan()),
        patch("main.run_agent", side_effect=["design", "review"]) as agent,
        patch("project.ollama.chat", return_value=reply(GOOD)) as builder,
        patch("project.check", side_effect=[RuntimeError("offline"), []]),
    ):
        with pytest.raises(RuntimeError, match="offline"):
            project.run(tmp_path)
        assert project.run(tmp_path)
        assert agent.call_count == 2
        builder.assert_called_once()


@pytest.mark.skipif(not os.getenv("AXEL_TEST_DOCKER"), reason="requires local Docker image")
def test_real_container_repair(tmp_path):
    start(tmp_path)
    with (
        patch("project._prepare_task", return_value=plan()),
        patch("main.run_agent", side_effect=["contract", "review"]) as agent,
        patch("project.ollama.chat", side_effect=[reply(BAD), reply(GOOD)]) as builder,
    ):
        assert not project.run(tmp_path, 1)
        assert project.run(tmp_path, 1)
        assert "actual" in builder.call_args.kwargs["messages"][1]["content"]
    assert check({"app.py": "raise ValueError('broken')"}, CASES[:1])[0]["exit_code"]
