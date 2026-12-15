from fastapi.testclient import TestClient

import api


class RecordingExecutor:
    def __init__(self) -> None:
        self.jobs: list[tuple[object, tuple[object, ...]]] = []

    def submit(self, function: object, *args: object) -> None:
        self.jobs.append((function, args))


def test_task_submission_status_and_history(
    tmp_path,
    monkeypatch,
) -> None:
    store = api.TaskStore(tmp_path / "tasks.sqlite3")
    monkeypatch.setattr(api, "task_store", store)
    executor = RecordingExecutor()
    monkeypatch.setattr(api, "executor", executor)
    client = TestClient(api.app)

    submitted = client.post("/api/tasks", json={"task": "  Build a report  "})

    assert submitted.status_code == 202
    task_id = submitted.json()["id"]
    assert submitted.json()["status"] == "queued"
    assert executor.jobs[0][1] == (task_id,)

    details = client.get(f"/api/tasks/{task_id}")
    status = client.get(f"/api/tasks/{task_id}/status")
    history = client.get("/api/history")
    assert details.json()["task"] == "Build a report"
    assert status.json()["status"] == "queued"
    assert history.json()[0]["id"] == task_id
    assert api.TaskStore(tmp_path / "tasks.sqlite3").get(task_id)["task"] == (
        "Build a report"
    )


def test_agent_and_skill_inventory_shapes(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        api,
        "task_store",
        api.TaskStore(tmp_path / "tasks.sqlite3"),
    )
    monkeypatch.setattr(api, "list_available_agents", lambda: ["python"])
    monkeypatch.setattr(api, "list_available_skills", lambda: ["Python"])
    monkeypatch.setattr(api, "load_skill", lambda skill: "# Python instructions")
    client = TestClient(api.app)

    agents = client.get("/api/agents")
    skills = client.get("/api/skills")

    assert agents.json() == [
        {"name": "python", "status": "available", "task_id": None}
    ]
    assert skills.json() == [
        {"name": "Python", "instructions": "# Python instructions"}
    ]


def test_feedback_queues_a_rerun_only_after_execution(
    tmp_path,
    monkeypatch,
) -> None:
    store = api.TaskStore(tmp_path / "tasks.sqlite3")
    monkeypatch.setattr(api, "task_store", store)
    executor = RecordingExecutor()
    monkeypatch.setattr(api, "executor", executor)
    client = TestClient(api.app)
    task_id = store.create("Improve this answer")["id"]

    conflict = client.post(
        f"/api/tasks/{task_id}/feedback",
        json={"feedback": "Add useful examples."},
    )
    assert conflict.status_code == 409

    store.update(
        task_id,
        status="completed",
        results=[
            {
                "id": "step_1",
                "skill": "Python",
                "output": "Initial result.",
            }
        ],
    )
    response = client.post(
        f"/api/tasks/{task_id}/feedback",
        json={"feedback": "Add useful examples."},
    )

    assert response.status_code == 202
    assert response.json() == {"id": task_id, "status": "queued"}
    assert executor.jobs[-1][1] == (task_id, "Add useful examples.")
    rerun = store.get(task_id)
    assert rerun["retry_count"] == 0
    assert rerun["results"] == []
    assert rerun["previous_results"][0]["output"] == "Initial result."


def test_background_worker_persists_execution_progress(
    tmp_path,
    monkeypatch,
) -> None:
    store = api.TaskStore(tmp_path / "tasks.sqlite3")
    monkeypatch.setattr(api, "task_store", store)
    task_id = store.create("Complete a test task")["id"]
    subtask = {
        "id": "step_1",
        "task": "Write the result.",
        "skill": "Python",
        "fallback_agents": [],
        "depends_on": [],
    }
    result = {
        "id": "step_1",
        "task": "Write the result.",
        "skill": "Python",
        "agent": "python",
        "output": "Done.",
    }

    def fake_execute_task(task, feedback, previous_results, progress_callback):
        progress_callback(
            {
                "event": "plan_ready",
                "subtasks": [subtask],
                "required_skills": ["Python"],
                "assigned_agents": ["python"],
                "acquired_skills": [],
            }
        )
        progress_callback(
            {
                "event": "attempt",
                "current_task": subtask["task"],
                "active_subtask_id": "step_1",
                "assigned_agent": "python",
                "retry_count": 1,
            }
        )
        progress_callback(
            {
                "event": "subtask_completed",
                "current_task": subtask["task"],
                "active_subtask_id": "step_1",
                "assigned_agent": "python",
                "result": result,
            }
        )
        progress_callback(
            {"event": "response_combined", "final_response": "Task result"}
        )
        progress_callback(
            {
                "event": "execution_completed",
                "subtasks": [subtask],
                "required_skills": ["Python"],
                "acquired_skills": [],
                "assigned_agents": ["python"],
                "results": [result],
                "final_response": "Task result",
                "confidence": 92,
                "assessment": "Complete.",
            }
        )

    monkeypatch.setattr(api, "execute_task", fake_execute_task)
    api._run_task(task_id)

    record = store.get(task_id)
    assert record["status"] == "completed"
    assert record["progress"] == 100
    assert record["retry_count"] == 1
    assert record["results"] == [result]
    assert record["final_response"] == "Task result"
    assert record["confidence"] == 92
