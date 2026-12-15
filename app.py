"""Streamlit user interface for AXEL EVOLVE."""

from __future__ import annotations

import os
from typing import Any

import requests
import streamlit as st


API_URL = os.environ.get("AXEL_API_URL", "http://localhost:8000").rstrip("/")
PAGES = (
    "Task Execution",
    "Dashboard",
    "Agent Monitor",
    "Skill Library",
    "Execution History",
)
ACTIVE_TASK_STATUSES = {"queued", "running"}
TERMINAL_TASK_STATUSES = {"completed", "failed"}

st.set_page_config(page_title="AXEL EVOLVE", page_icon="⚡", layout="wide")


def api_request(
    method: str,
    path: str,
    *,
    payload: dict[str, Any] | None = None,
) -> Any | None:
    try:
        response = requests.request(
            method,
            f"{API_URL}{path}",
            json=payload,
            timeout=10,
        )
        response.raise_for_status()
        return response.json()
    except requests.RequestException as error:
        st.error(f"Could not reach the AXEL API: {error}")
        return None


def render_task(task_id: str) -> str | None:
    status = api_request("GET", f"/api/tasks/{task_id}/status")
    record = api_request("GET", f"/api/tasks/{task_id}")
    if not isinstance(status, dict) or not isinstance(record, dict):
        return None

    st.subheader("Current task")
    st.write(record["task"])
    left, middle, right = st.columns(3)
    left.metric("Status", status["status"].title())
    middle.metric("Execution progress", f'{status["progress"]}%')
    right.metric("Retry count", status["retry_count"])
    st.progress(status["progress"])
    if status["current_task"]:
        st.caption(f'Working on: {status["current_task"]}')
    if status["error"]:
        st.error(status["error"])

    st.subheader("Generated subtasks")
    completed = set(record["completed_subtasks"])
    subtasks = record["subtasks"]
    if subtasks:
        st.dataframe(
            [
                {
                    "Subtask": subtask["task"],
                    "Skill": subtask["skill"],
                    "Agent": next(
                        (
                            result["agent"]
                            for result in record["results"]
                            if result["id"] == subtask["id"]
                        ),
                        record.get("active_agent")
                        if subtask["id"] == record.get("active_subtask_id")
                        else subtask["skill"],
                    ),
                    "Status": (
                        "Complete"
                        if subtask["id"] in completed
                        else "In progress"
                        if subtask["id"] == record.get("active_subtask_id")
                        else "Pending"
                    ),
                }
                for subtask in subtasks
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Subtasks appear after task analysis.")

    agents = record["assigned_agents"]
    skills = record["required_skills"]
    st.write("**Assigned agents:**", ", ".join(agents) if agents else "Not assigned yet")
    st.write("**Acquired skills:**", ", ".join(record["acquired_skills"]) or "None")
    st.write("**Required skills:**", ", ".join(skills) if skills else "Not analyzed yet")

    if record["final_response"]:
        st.subheader("Final response")
        st.markdown(record["final_response"])
        if record["confidence"] is None:
            st.info(record["assessment"])
        else:
            st.metric("Confidence score", f'{record["confidence"]}/100')
            st.caption(record["assessment"])

    if record["status"] in {"completed", "failed"}:
        with st.form(f"feedback-form-{task_id}"):
            feedback = st.text_area("Feedback for a rerun")
            submitted = st.form_submit_button("Apply feedback and rerun")
        if submitted:
            response = api_request(
                "POST",
                f"/api/tasks/{task_id}/feedback",
                payload={"feedback": feedback},
            )
            if response:
                st.success("Feedback submitted. The task is queued for rerun.")
                st.rerun()
    return status["status"]


@st.fragment(run_every="2s")
def render_polling_task(task_id: str) -> None:
    status = render_task(task_id)
    if status in TERMINAL_TASK_STATUSES:
        st.rerun()


@st.fragment
def render_static_task(task_id: str) -> None:
    render_task(task_id)


def render_active_task(task_id: str, status: str) -> None:
    if status in ACTIVE_TASK_STATUSES:
        render_polling_task(task_id)
    else:
        render_static_task(task_id)


def render_task_execution() -> None:
    st.title("Task Execution")
    st.caption("Submit a request and follow its agents from planning through response.")
    with st.form("task-submit-form"):
        prompt = st.text_area("Current task", height=150, placeholder="Describe the task AXEL should complete...")
        submit = st.form_submit_button("Submit task", type="primary")
    if submit:
        response = api_request("POST", "/api/tasks", payload={"task": prompt})
        if response:
            st.session_state["active_task_id"] = response["id"]
            st.rerun()

    task_id = st.session_state.get("active_task_id")
    if task_id:
        status = api_request("GET", f"/api/tasks/{task_id}/status")
        if isinstance(status, dict):
            render_active_task(task_id, status["status"])
    else:
        st.info("Submit a task to view its plan, agents, skills, progress, and result.")


def render_dashboard() -> None:
    st.title("Dashboard")
    history = api_request("GET", "/api/history?limit=200")
    if not isinstance(history, list):
        return
    total = len(history)
    completed = sum(record["status"] == "completed" for record in history)
    active = sum(record["status"] in {"queued", "running"} for record in history)
    failed = sum(record["status"] == "failed" for record in history)
    first, second, third, fourth = st.columns(4)
    first.metric("Tasks", total)
    second.metric("Completed", completed)
    third.metric("In progress", active)
    fourth.metric("Failed", failed)
    st.subheader("Recent executions")
    st.dataframe(
        [
            {
                "Task": record["task"],
                "Status": record["status"].title(),
                "Progress": f'{record["progress"]}%',
                "Confidence": (
                    f'{record["confidence"]}/100'
                    if record["confidence"] is not None
                    else "—"
                ),
                "Created": record["created_at"],
            }
            for record in history[:10]
        ],
        use_container_width=True,
        hide_index=True,
    )


def render_agent_monitor() -> None:
    st.title("Agent Monitor")
    agents = api_request("GET", "/api/agents")
    if isinstance(agents, list):
        st.dataframe(agents, use_container_width=True, hide_index=True)


def render_skill_library() -> None:
    st.title("Skill Library")
    skills = api_request("GET", "/api/skills")
    if isinstance(skills, list):
        st.write(f"{len(skills)} acquired skills")
        for skill in skills:
            with st.expander(skill["name"]):
                st.markdown(skill["instructions"])


def render_history() -> None:
    st.title("Execution History")
    history = api_request("GET", "/api/history?limit=200")
    if not isinstance(history, list):
        return
    if not history:
        st.info("No tasks have been submitted yet.")
        return
    options = {
        f'{record["created_at"]} — {record["task"][:80]} ({record["status"]})':
            record
        for record in history
    }
    selected = st.selectbox("Previous task", options)
    if selected:
        record = options[selected]
        render_active_task(record["id"], record["status"])


st.sidebar.title("AXEL EVOLVE")
selected_page = st.sidebar.radio("Workspace", PAGES)
{
    "Task Execution": render_task_execution,
    "Dashboard": render_dashboard,
    "Agent Monitor": render_agent_monitor,
    "Skill Library": render_skill_library,
    "Execution History": render_history,
}[selected_page]()
