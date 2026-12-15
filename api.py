"""HTTP API and background task execution for AXEL EVOLVE."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from agents.agentgenerator import list_available_agents
from main import execute_task
from skills.skillregister import list_available_skills, load_skill


logger = logging.getLogger(__name__)
app = FastAPI(title="AXEL EVOLVE API")
executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="axel-task")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskStore:
    """Small SQLite-backed store for task state and execution history."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    task TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    data TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS tasks_created_at ON tasks(created_at)"
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    def create(self, task: str) -> dict[str, Any]:
        task_id = str(uuid4())
        timestamp = _now()
        record: dict[str, Any] = {
            "id": task_id,
            "task": task,
            "status": "queued",
            "created_at": timestamp,
            "updated_at": timestamp,
            "current_task": "",
            "subtasks": [],
            "required_skills": [],
            "assigned_agents": [],
            "acquired_skills": [],
            "previous_results": [],
            "results": [],
            "completed_subtasks": [],
            "retry_counts": {},
            "progress": 0,
            "retry_count": 0,
            "final_response": "",
            "confidence": None,
            "assessment": "",
            "error": "",
            "feedback": "",
        }
        with self._lock, closing(self._connect()) as connection, connection:
            connection.execute(
                "INSERT INTO tasks (id, task, status, created_at, updated_at, data) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    task_id,
                    task,
                    record["status"],
                    timestamp,
                    timestamp,
                    json.dumps(record),
                ),
            )
        return record

    def get(self, task_id: str) -> dict[str, Any] | None:
        with self._lock, closing(self._connect()) as connection, connection:
            row = connection.execute(
                "SELECT data FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        return json.loads(row["data"]) if row is not None else None

    def update(self, task_id: str, **updates: Any) -> dict[str, Any] | None:
        with self._lock, closing(self._connect()) as connection, connection:
            row = connection.execute(
                "SELECT data FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            if row is None:
                return None
            record = json.loads(row["data"])
            record.update(updates)
            record["updated_at"] = _now()
            connection.execute(
                "UPDATE tasks SET status = ?, updated_at = ?, data = ? WHERE id = ?",
                (
                    record["status"],
                    record["updated_at"],
                    json.dumps(record),
                    task_id,
                ),
            )
        return record

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, closing(self._connect()) as connection, connection:
            rows = connection.execute(
                "SELECT data FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [json.loads(row["data"]) for row in rows]


task_store = TaskStore(os.environ.get("AXEL_TASK_DB", "data/tasks.sqlite3"))


def _persist_progress(task_id: str, event: dict[str, Any]) -> None:
    current = task_store.get(task_id)
    if current is None:
        raise RuntimeError(f"Task '{task_id}' no longer exists.")

    event_type = event.get("event")
    updates: dict[str, Any] = {}
    if event_type == "skill_acquired":
        skills = current["acquired_skills"]
        if event["skill"] not in skills:
            updates["acquired_skills"] = [*skills, event["skill"]]
    elif event_type == "plan_ready":
        updates.update(
            subtasks=event["subtasks"],
            required_skills=event["required_skills"],
            assigned_agents=event["assigned_agents"],
            acquired_skills=event["acquired_skills"],
            progress=5,
        )
    elif event_type == "subtask_started":
        updates.update(
            current_task=event["current_task"],
            active_subtask_id=event["active_subtask_id"],
            active_agent=event["assigned_agent"],
        )
    elif event_type == "attempt":
        retry_counts = dict(current.get("retry_counts", {}))
        retry_counts[event["active_subtask_id"]] = event["retry_count"]
        updates.update(
            current_task=event["current_task"],
            active_subtask_id=event["active_subtask_id"],
            active_agent=event["assigned_agent"],
            retry_counts=retry_counts,
            retry_count=sum(retry_counts.values()),
        )
    elif event_type == "subtask_completed":
        completed = current["completed_subtasks"]
        if event["active_subtask_id"] not in completed:
            completed = [*completed, event["active_subtask_id"]]
        results = current["results"]
        if not any(result["id"] == event["result"]["id"] for result in results):
            results = [*results, event["result"]]
        assigned_agents = current["assigned_agents"]
        if event["assigned_agent"] not in assigned_agents:
            assigned_agents = [*assigned_agents, event["assigned_agent"]]
        total = len(current["subtasks"])
        updates.update(
            completed_subtasks=completed,
            results=results,
            assigned_agents=assigned_agents,
            progress=round(5 + (90 * len(completed) / total)) if total else 95,
        )
    elif event_type == "response_combined":
        updates["final_response"] = event["final_response"]
    elif event_type == "execution_completed":
        updates.update(
            subtasks=event["subtasks"],
            required_skills=event["required_skills"],
            acquired_skills=event["acquired_skills"],
            assigned_agents=event["assigned_agents"],
            results=event["results"],
            final_response=event["final_response"],
            confidence=event["confidence"],
            assessment=event["assessment"],
            progress=100,
        )
    if updates:
        task_store.update(task_id, **updates)


def _run_task(task_id: str, feedback: str = "") -> None:
    record = task_store.get(task_id)
    if record is None:
        logger.error("Cannot execute missing task %s", task_id)
        return
    task_store.update(
        task_id,
        status="running",
        error="",
        feedback=feedback,
        current_task="Preparing task plan",
    )
    try:
        execute_task(
            record["task"],
            feedback=feedback,
            previous_results=record["previous_results"] if feedback else None,
            progress_callback=lambda event: _persist_progress(task_id, event),
        )
        task_store.update(
            task_id,
            status="completed",
            current_task="",
            previous_results=[],
        )
    except Exception as error:
        logger.exception("Task %s failed", task_id)
        task_store.update(
            task_id,
            status="failed",
            error=str(error) or error.__class__.__name__,
            current_task="",
        )


class TaskSubmission(BaseModel):
    task: str


class FeedbackSubmission(BaseModel):
    feedback: str


@app.post("/api/tasks", status_code=202)
def submit_task(request: TaskSubmission) -> dict[str, Any]:
    task = request.task.strip()
    if not task:
        raise HTTPException(status_code=422, detail="Task cannot be empty.")
    record = task_store.create(task)
    executor.submit(_run_task, record["id"])
    return {"id": record["id"], "status": record["status"]}


@app.get("/api/tasks/{task_id}")
def get_task(task_id: str) -> dict[str, Any]:
    record = task_store.get(task_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Task not found.")
    return record


@app.get("/api/tasks/{task_id}/status")
def get_task_status(task_id: str) -> dict[str, Any]:
    record = task_store.get(task_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Task not found.")
    return {
        key: record[key]
        for key in (
            "id",
            "status",
            "progress",
            "retry_count",
            "current_task",
            "error",
            "updated_at",
        )
    }


@app.get("/api/agents")
def get_agents() -> list[dict[str, Any]]:
    active_by_agent = {
        record.get("active_agent"): record["id"]
        for record in task_store.list(limit=200)
        if record["status"] == "running" and record.get("active_agent")
    }
    return [
        {
            "name": agent,
            "status": "busy" if agent in active_by_agent else "available",
            "task_id": active_by_agent.get(agent),
        }
        for agent in list_available_agents()
    ]


@app.get("/api/skills")
def get_skills() -> list[dict[str, str]]:
    return [
        {"name": skill, "instructions": load_skill(skill) or ""}
        for skill in list_available_skills()
    ]


@app.get("/api/history")
def get_history(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
    return task_store.list(limit=limit)


@app.post("/api/tasks/{task_id}/feedback", status_code=202)
def submit_feedback(
    task_id: str,
    request: FeedbackSubmission,
) -> dict[str, str]:
    feedback = request.feedback.strip()
    if not feedback:
        raise HTTPException(status_code=422, detail="Feedback cannot be empty.")
    record = task_store.get(task_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Task not found.")
    if record["status"] not in {"completed", "failed"}:
        raise HTTPException(
            status_code=409,
            detail="Feedback can only be submitted after task execution finishes.",
        )
    task_store.update(
        task_id,
        status="queued",
        progress=0,
        retry_count=0,
        retry_counts={},
        current_task="",
        active_agent="",
        active_subtask_id="",
        final_response="",
        previous_results=record["results"],
        results=[],
        assigned_agents=[],
        confidence=None,
        assessment="",
        error="",
        completed_subtasks=[],
    )
    executor.submit(_run_task, task_id, feedback)
    return {"id": task_id, "status": "queued"}
