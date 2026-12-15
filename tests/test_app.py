from pathlib import Path

from streamlit.testing.v1 import AppTest


class FakeResponse:
    def __init__(self, value: dict[str, object]) -> None:
        self.value = value

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, object]:
        return self.value


def test_completed_task_renders_final_state(monkeypatch) -> None:
    status = {
        "id": "finished-task",
        "status": "completed",
        "progress": 100,
        "retry_count": 0,
        "current_task": "",
        "error": "",
        "updated_at": "2026-12-15T00:00:00+00:00",
    }
    record = {
        **status,
        "task": "Write a greeting",
        "subtasks": [],
        "required_skills": [],
        "assigned_agents": [],
        "acquired_skills": [],
        "completed_subtasks": [],
        "results": [],
        "final_response": "Hello, world!",
        "confidence": 95,
        "assessment": "Complete.",
    }

    def fake_request(method, url, *, json, timeout):
        response_data = record if url.endswith("/finished-task") else status
        return FakeResponse(response_data)

    monkeypatch.setattr("requests.request", fake_request)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
    app.session_state["active_task_id"] = "finished-task"

    app.run()

    assert not app.exception
    assert any(item.value == "Hello, world!" for item in app.markdown)
    assert sum(item.value == "Generated subtasks" for item in app.subheader) == 1
