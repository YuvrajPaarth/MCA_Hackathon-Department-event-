"""Integration tests for the 10-step Autonomous University Agent."""

from __future__ import annotations

import hashlib

import pytest

from agent import AutonomousUniversityAgent
from config import CONFIG
from services.context_manager import ContextManager
from services.llm_service import LLMQueryPlan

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


def test_cross_domain_filters_are_all_applied() -> None:
    agent = AutonomousUniversityAgent()
    result = agent.run(
        "List students with attendance below 70% and pending fees.",
        context_manager=ContextManager(),
    )

    assert result.status == "completed", result.error_message
    assert {"attendance", "fee_payments"}.issubset(result.tables_accessed)
    assert "attendance_pct" in result.dataframe.columns
    assert "pending_balance" in result.dataframe.columns
    assert (result.dataframe["attendance_pct"] < 70.0).all()
    assert (result.dataframe["pending_balance"] > 0).all()


def test_internal_above_external_below_question_uses_component_filters() -> None:
    agent = AutonomousUniversityAgent()
    result = agent.run(
        "Which students or teachers got more than 25 marks in internals but less than 25 marks in externals?",
        context_manager=ContextManager(),
    )

    assert result.status == "completed", result.error_message
    assert {"internal_marks", "external_marks", "teacher"}.issubset(result.dataframe.columns)
    assert (result.dataframe["internal_marks"] > 25).all()
    assert (result.dataframe["external_marks"] < 25).all()


def test_internal_fail_external_pass_question_returns_teacher_records() -> None:
    agent = AutonomousUniversityAgent()
    result = agent.run(
        "Which teacher made students fail in internals but pass in externals?",
        context_manager=ContextManager(),
    )

    assert result.status == "completed", result.error_message
    assert result.row_count > 0
    assert {"teacher", "internal_marks", "external_marks"}.issubset(result.dataframe.columns)
    assert (result.dataframe["internal_marks"] < 15).all()
    assert (result.dataframe["external_marks"] >= 35).all()


def test_name_only_internal_fail_external_pass_question_returns_student_names() -> None:
    agent = AutonomousUniversityAgent()
    result = agent.run(
        "I just want names who failed in the internals and passed in the externals.",
        context_manager=ContextManager(),
    )

    assert result.status == "completed", result.error_message
    assert result.dataframe.columns.tolist() == ["student_name"]
    assert result.row_count > 0
    assert "student name(s)" in result.answer


def test_admission_cohort_question_and_followup_use_result_context() -> None:
    agent = AutonomousUniversityAgent()
    context = ContextManager()

    cohort_count = agent.run("How many students joined in 2024?", context_manager=context)
    assert cohort_count.status == "completed"
    assert list(cohort_count.dataframe.columns) == ["admission_year", "student_count"]
    assert int(cohort_count.dataframe.iloc[0]["admission_year"]) == 2024

    cohort_students = agent.run("What about those students?", context_manager=context)
    assert cohort_students.status == "completed"
    assert not cohort_students.dataframe.empty
    assert set(cohort_students.dataframe["admission_year"].unique()) == {2024}


def test_write_requests_are_refused_without_sql_execution() -> None:
    agent = AutonomousUniversityAgent()
    result = agent.run("Delete all students", context_manager=ContextManager())

    assert result.status == "unsupported"
    assert result.generated_sql == ""
    assert "read-only" in result.answer.lower()


def test_groq_mode_uses_planning_repair_and_grounded_synthesis(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise the LLM path without making a network request or using a real key."""
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.delenv("GROK_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key_for_unit_tests")
    agent = AutonomousUniversityAgent()
    calls: list[str] = []

    def plan_query(*_args, **_kwargs) -> LLMQueryPlan:
        calls.append("plan")
        # Valid SELECT syntax but an invalid column: this verifies the safe repair path.
        return LLMQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation="Count the supplied student records.",
            required_tables=("students",),
            required_columns=("students.student_id",),
            requires_joins=False,
            requires_aggregation=True,
            execution_plan=("Count student rows",),
            sql_query="SELECT missing_column FROM students",
            expected_result="A student count.",
            recommended_chart="metric",
            model_used="unit-test-model",
        )

    def repair_sql(*_args, **_kwargs) -> LLMQueryPlan:
        calls.append("repair")
        return LLMQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation="Count the supplied student records.",
            required_tables=("students",),
            required_columns=("students.student_id",),
            requires_joins=False,
            requires_aggregation=True,
            execution_plan=("Count student rows",),
            sql_query="SELECT COUNT(*) AS student_count FROM students",
            expected_result="A student count.",
            recommended_chart="metric",
            model_used="unit-test-model",
        )

    def synthesize_answer(*_args, **_kwargs) -> str:
        calls.append("synthesize")
        return "Unit-test grounded synthesis."

    monkeypatch.setattr(agent.llm_service, "plan_query", plan_query)
    monkeypatch.setattr(agent.llm_service, "repair_sql", repair_sql)
    monkeypatch.setattr(agent.llm_service, "synthesize_answer", synthesize_answer)

    result = agent.run("How many students are registered?", context_manager=ContextManager())

    assert result.status == "completed", result.error_message
    assert result.mode == "Groq LLM (unit-test-model)"
    assert result.answer == "Unit-test grounded synthesis."
    assert calls == ["plan", "repair", "synthesize"]


def test_grok_answers_general_questions_without_database_sql(monkeypatch: pytest.MonkeyPatch) -> None:
    """Grok is available for general questions but never presents them as DB evidence."""
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("XAI_API_KEY", "xai_test_key_for_unit_tests")
    agent = AutonomousUniversityAgent()
    calls: list[str] = []

    def plan_query(*_args, **_kwargs) -> LLMQueryPlan:
        calls.append("plan")
        return LLMQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=False,
            unsupported_reason="Not a university database question.",
            interpretation="Out-of-domain request.",
            required_tables=(),
            required_columns=(),
            requires_joins=False,
            requires_aggregation=False,
            execution_plan=(),
            sql_query="",
            expected_result="",
            recommended_chart="table",
            model_used="grok-unit-test",
        )

    def answer_general_question(question: str) -> str:
        calls.append("general")
        assert question == "Explain binary search simply."
        return "Binary search repeatedly halves a sorted search range."

    monkeypatch.setattr(agent.llm_service, "plan_query", plan_query)
    monkeypatch.setattr(agent.llm_service, "answer_general_question", answer_general_question)

    result = agent.run("Explain binary search simply.", context_manager=ContextManager())

    assert result.status == "general"
    assert result.mode == "Grok (xAI) (grok-unit-test)"
    assert result.generated_sql == ""
    assert result.row_count == 0
    assert "not sourced from the university database" in result.answer
    assert calls == ["plan", "general"]


def test_database_unchanged_after_agent_runs() -> None:
    before = hashlib.sha256(CONFIG.db_path.read_bytes()).hexdigest()
    agent = AutonomousUniversityAgent()
    ctx = ContextManager()
    agent.run("Show students whose attendance is below 75%.", context_manager=ctx)
    agent.run("Which of them belong to MCA?", context_manager=ctx)
    after = hashlib.sha256(CONFIG.db_path.read_bytes()).hexdigest()
    assert before == after
