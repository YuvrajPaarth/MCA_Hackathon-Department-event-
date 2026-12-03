"""Integration tests for the 10-step Autonomous University Agent."""

from __future__ import annotations

import hashlib

import pytest

from agent import AutonomousUniversityAgent
from config import CONFIG
from services.context_manager import ContextManager

EXAMPLE_QUESTIONS = [
    "How many students are enrolled in each department?",
    "Which department has the highest number of students?",
    "Show students whose attendance is below 75%.",
    "Which students have outstanding fee balances?",
    "What is the average examination mark for each department?",
    "Find students who have low attendance and low academic performance.",
    "Which courses have the highest average examination marks?",
    "Compare student performance across departments.",
    "Show the total fees, amount paid and pending balance for students.",
    "Which faculty members handle the courses in the MCA department?",
]


@pytest.mark.parametrize("question", EXAMPLE_QUESTIONS)
def test_example_questions_end_to_end(question: str) -> None:
    agent = AutonomousUniversityAgent()
    ctx = ContextManager()
    result = agent.run(question, context_manager=ctx)

    assert result.status == "completed", f"Failed for '{question}': {result.error_message}"
    assert result.generated_sql != ""
    assert result.row_count > 0
    assert not result.dataframe.empty
    assert len(result.trace_steps) == 10
    assert all(s.status in {"completed", "warning"} for s in result.trace_steps)


def test_followup_conversation_memory() -> None:
    agent = AutonomousUniversityAgent()
    ctx = ContextManager()

    r1 = agent.run("Show students whose attendance is below 75%.", context_manager=ctx)
    assert r1.status == "completed"
    assert r1.row_count > 0

    r2 = agent.run("Which of them belong to MCA?", context_manager=ctx)
    assert r2.status == "completed"
    assert not r2.dataframe.empty
    assert set(r2.dataframe["department"].unique()) == {"MCA"}
    assert r2.row_count <= r1.row_count


def test_unsupported_and_ambiguous_questions_handled_safely() -> None:
    agent = AutonomousUniversityAgent()
    ctx = ContextManager()

    r_unsupported = agent.run("What is the weather forecast in Bangalore tomorrow?", context_manager=ctx)
    assert r_unsupported.status == "unsupported"
    assert r_unsupported.generated_sql == ""

    r_ambiguous = agent.run("students", context_manager=ctx)
    assert r_ambiguous.status == "clarification"
    assert r_ambiguous.generated_sql == ""


def test_database_unchanged_after_agent_runs() -> None:
    before = hashlib.sha256(CONFIG.db_path.read_bytes()).hexdigest()
    agent = AutonomousUniversityAgent()
    ctx = ContextManager()
    agent.run("Show students whose attendance is below 75%.", context_manager=ctx)
    agent.run("Which of them belong to MCA?", context_manager=ctx)
    after = hashlib.sha256(CONFIG.db_path.read_bytes()).hexdigest()
    assert before == after
