"""Autonomous 10-step University Intelligence Agent orchestrator."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

import pandas as pd

from config import CONFIG, logger
from database import DatabaseError, QueryExecutionResult, execute_validated_sql
from query_engine import FallbackQueryPlan, build_fallback_query_plan, is_component_assessment_question
from services.context_manager import ContextManager, ConversationTurn
from services.llm_service import LLMQueryPlan, LLMServiceError, UniversityLLMService
from services.schema_service import (
    DatabaseSchemaSnapshot,
    format_schema_for_llm,
    inspect_database_schema,
)
from sql_validator import validate_sql
from visualizations import build_agent_chart


@dataclass(frozen=True)
class AgentTraceStep:
    """Single real execution step recorded for the Agent Activity Monitor."""

    step_number: int
    stage_code: str
    title: str
    status: str  # completed | warning | failed | skipped
    detail: str
    duration_ms: float
    timestamp: str


@dataclass
class AgentRunResult:
    """Complete output of one autonomous agent execution cycle."""

    question: str
    timestamp: str
    mode: str  # "Grok (xAI)" | "Groq LLM" | "Fallback Engine"
    status: str  # "completed" | "general" | "clarification" | "unsupported" | "error"
    interpretation: str
    required_tables: tuple[str, ...]
    required_columns: tuple[str, ...]
    execution_plan: tuple[str, ...]
    generated_sql: str
    tables_accessed: tuple[str, ...]
    row_count: int
    execution_ms: float
    total_duration_ms: float
    answer: str
    dataframe: pd.DataFrame
    chart: Any | None
    chart_type: str
    analysis_metrics: dict[str, Any]
    trace_steps: list[AgentTraceStep] = field(default_factory=list)
    error_message: str | None = None


def _now_str() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _compute_dataframe_insights(df: pd.DataFrame) -> tuple[dict[str, Any], str]:
    """Compute truthful quantitative statistics on the retrieved DataFrame."""
    if df.empty:
        return {"rows": 0}, "0 rows returned."

    metrics: dict[str, Any] = {
        "rows": int(len(df)),
        "columns": list(df.columns),
    }
    summary_lines = [f"Retrieved {len(df)} record(s) across {len(df.columns)} column(s)."]

    numeric_cols = [
        col for col in df.select_dtypes(include="number").columns if "id" not in col.lower() and col.lower() != "semester" and col.lower() != "admission_year"
    ]
    numeric_stats: dict[str, dict[str, float]] = {}
    for col in numeric_cols[:5]:
        series = df[col].dropna()
        if series.empty:
            continue
        col_stat = {
            "min": round(float(series.min()), 2),
            "max": round(float(series.max()), 2),
            "mean": round(float(series.mean()), 2),
            "sum": round(float(series.sum()), 2),
        }
        numeric_stats[col] = col_stat
        summary_lines.append(
            f"- {col}: min={col_stat['min']:g}, avg={col_stat['mean']:g}, max={col_stat['max']:g}, sum={col_stat['sum']:g}"
        )

    metrics["numeric_stats"] = numeric_stats

    if "department" in df.columns and len(df) > 1:
        dept_counts = df["department"].value_counts().to_dict()
        metrics["department_breakdown"] = {str(k): int(v) for k, v in dept_counts.items()}

    return metrics, "\n".join(summary_lines)


def _format_deterministic_answer(
    question: str,
    interpretation: str,
    df: pd.DataFrame,
    metrics: dict[str, Any],
    truncated: bool,
) -> str:
    """Build a crisp, strictly factual response grounded directly in the retrieved records."""
    if df.empty:
        return (
            f"I executed the query for **\"{interpretation}\"** against the university database, "
            "and **0 matching records** were found."
        )

    row_count = len(df)
    lines: list[str] = []

    # Name-only requests should be answered as a clean list, not as a summary
    # of hidden rows. This is used for questions such as “give teacher names”.
    if len(df.columns) == 1:
        column = str(df.columns[0])
        values = [str(value) for value in df[column].dropna().drop_duplicates().tolist()]
        label = column.replace("_", " ").title()
        lines.append(f"Found **{len(values)} {label.lower()}(s)** matching your request:")
        lines.extend(f"- **{value}**" for value in values)
        return "\n".join(lines)

    if row_count == 1 and len(df.columns) <= 8:
        row = df.iloc[0]
        kv_pairs = ", ".join(f"**{col}**: `{row[col]}`" for col in df.columns)
        lines.append(f"Found **1 matching record** for your request ({interpretation}):")
        lines.append(f"- {kv_pairs}")
        return "\n".join(lines)

    cap_note = f" (displaying first {row_count} rows due to safety limit)" if truncated else ""
    lines.append(f"Retrieved **{row_count} record(s)**{cap_note} for: *{interpretation}*.")

    # Highlight key findings cleanly based on actual columns present.
    if row_count <= 12 and len(df.columns) <= 6:
        cat_col = df.columns[0]
        num_cols = [c for c in df.columns[1:] if pd.api.types.is_numeric_dtype(df[c])]
        if num_cols:
            lines.append("\n**Key Breakdown:**")
            for _, row in df.iterrows():
                parts = [f"{col}: **{row[col]:,.2f}**" if isinstance(row[col], float) else f"{col}: **{row[col]}**" for col in num_cols[:4]]
                lines.append(f"- **{row[cat_col]}** — " + " | ".join(parts))

    dept_breakdown = metrics.get("department_breakdown")
    if dept_breakdown and row_count > 12:
        dept_str = ", ".join(f"{k}: **{v}**" for k, v in dept_breakdown.items())
        lines.append(f"\n**Department Breakdown:** {dept_str}")

    numeric_stats = metrics.get("numeric_stats") or {}
    if numeric_stats and (row_count > 12 or len(df.columns) > 6):
        lines.append("\n**Computed Summary Metrics:**")
        for col, st in list(numeric_stats.items())[:4]:
            lines.append(
                f"- `{col}` — Avg: **{st['mean']:,.2f}** | Min: **{st['min']:,.2f}** | Max: **{st['max']:,.2f}** | Total: **{st['sum']:,.2f}**"
            )

    lines.append("\nInspect the interactive chart and data table below for complete details.")
    return "\n".join(lines)


class AutonomousUniversityAgent:
    """10-step autonomous agent coordinating NL understanding, SQL validation, DB execution, and visualization."""

    def __init__(self) -> None:
        self.llm_service = UniversityLLMService()

    def run(
        self,
        question: str,
        context_manager: ContextManager,
        schema_snapshot: DatabaseSchemaSnapshot | None = None,
        progress_callback: Callable[[AgentTraceStep], None] | None = None,
    ) -> AgentRunResult:
        """Execute all 10 autonomous agent steps truthfully with live telemetry."""
        overall_start = time.perf_counter()
        trace: list[AgentTraceStep] = []

        def emit(
            step_number: int,
            stage_code: str,
            title: str,
            status: str,
            detail: str,
            started_at: float,
        ) -> None:
            step = AgentTraceStep(
                step_number=step_number,
                stage_code=stage_code,
                title=title,
                status=status,
                detail=detail,
                duration_ms=round((time.perf_counter() - started_at) * 1000.0, 2),
                timestamp=_now_str(),
            )
            trace.append(step)
            if progress_callback is not None:
                progress_callback(step)

        # Ensure schema snapshot is live
        t0 = time.perf_counter()
        try:
            snapshot = schema_snapshot or inspect_database_schema()
        except DatabaseError as exc:
            emit(1, "UNDERSTAND", "Request Received & Schema Check", "failed", str(exc), t0)
            return AgentRunResult(
                question=question,
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                mode="Unavailable",
                status="error",
                interpretation="Database connection error.",
                required_tables=(),
                required_columns=(),
                execution_plan=(),
                generated_sql="",
                tables_accessed=(),
                row_count=0,
                execution_ms=0.0,
                total_duration_ms=round((time.perf_counter() - overall_start) * 1000.0, 2),
                answer=f"Database unavailable: {exc}",
                dataframe=pd.DataFrame(),
                chart=None,
                chart_type="none",
                analysis_metrics={},
                trace_steps=trace,
                error_message=str(exc),
            )

        schema_prompt = format_schema_for_llm(snapshot)
        context_prompt = context_manager.format_context_for_llm()
        is_followup = context_manager.is_followup(question)

        # STEP 1 - UNDERSTAND
        s1 = time.perf_counter()
        mode = CONFIG.llm_provider or "Fallback Engine"
        plan: LLMQueryPlan | FallbackQueryPlan | None = None
        fallback_reason: str | None = None

        # Keep precise component-level assessment predicates deterministic. This
        # prevents a remote model from collapsing a new internal/external
        # question into a previously seen attendance query.
        if is_component_assessment_question(question):
            plan = build_fallback_query_plan(question, snapshot, context_manager)
            mode = "Fallback Engine (Local Schema-Aware)"
            fallback_reason = "Exact internal/external assessment filter handled locally."
        elif CONFIG.has_llm_provider:
            try:
                plan = self.llm_service.plan_query(question, schema_prompt, context_prompt)
                mode = f"{CONFIG.llm_provider} ({plan.model_used})"
            except LLMServiceError as exc:
                fallback_reason = str(exc)
                logger.warning("Switching to local schema-aware fallback: %s", exc)

        if plan is None:
            plan = build_fallback_query_plan(question, snapshot, context_manager)
            mode = "Fallback Engine (Local Schema-Aware)"

        understand_note = f"{plan.interpretation}"
        if is_followup and context_manager.last_turn is not None:
            understand_note += " [Follow-up context applied]"
        if fallback_reason:
            understand_note += f" [LLM fallback reason: {fallback_reason}]"

        emit(1, "UNDERSTAND", "Natural-Language Interpretation", "completed", understand_note, s1)

        # Handle clarification or unsupported early (truthful non-execution)
        if plan.needs_clarification:
            emit(2, "ANALYSE", "Schema & Intent Check", "warning", "Request is ambiguous; clarification needed.", time.perf_counter())
            return AgentRunResult(
                question=question,
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                mode=mode,
                status="clarification",
                interpretation=plan.interpretation,
                required_tables=plan.required_tables,
                required_columns=plan.required_columns,
                execution_plan=plan.execution_plan,
                generated_sql="",
                tables_accessed=(),
                row_count=0,
                execution_ms=0.0,
                total_duration_ms=round((time.perf_counter() - overall_start) * 1000.0, 2),
                answer=plan.clarification_question or "Could you please clarify your question with more detail?",
                dataframe=pd.DataFrame(),
                chart=None,
                chart_type="none",
                analysis_metrics={},
                trace_steps=trace,
            )

        if not plan.is_supported:
            if CONFIG.has_llm_provider and mode.startswith(("Grok", "Groq")):
                general_start = time.perf_counter()
                try:
                    general_answer = self.llm_service.answer_general_question(question)
                    emit(
                        2,
                        "GENERAL_ANSWER",
                        "Grok General-Purpose Answer",
                        "completed",
                        "Answered with Grok; no university database query was generated or executed.",
                        general_start,
                    )
                    return AgentRunResult(
                        question=question,
                        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        mode=mode,
                        status="general",
                        interpretation="General Grok answer; not a university database result.",
                        required_tables=(),
                        required_columns=(),
                        execution_plan=("Route non-database question to Grok",),
                        generated_sql="",
                        tables_accessed=(),
                        row_count=0,
                        execution_ms=0.0,
                        total_duration_ms=round((time.perf_counter() - overall_start) * 1000.0, 2),
                        answer=(
                            "**Grok answer - not sourced from the university database:**\n\n"
                            f"{general_answer}"
                        ),
                        dataframe=pd.DataFrame(),
                        chart=None,
                        chart_type="none",
                        analysis_metrics={},
                        trace_steps=trace,
                    )
                except LLMServiceError as exc:
                    logger.warning("Grok general answer unavailable: %s", exc)
            emit(2, "ANALYSE", "Domain Compatibility Check", "warning", plan.unsupported_reason or "Out-of-domain request.", time.perf_counter())
            return AgentRunResult(
                question=question,
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                mode=mode,
                status="unsupported",
                interpretation=plan.interpretation,
                required_tables=plan.required_tables,
                required_columns=plan.required_columns,
                execution_plan=plan.execution_plan,
                generated_sql="",
                tables_accessed=(),
                row_count=0,
                execution_ms=0.0,
                total_duration_ms=round((time.perf_counter() - overall_start) * 1000.0, 2),
                answer=plan.unsupported_reason or "I can only answer questions supported by the Alliance University database.",
                dataframe=pd.DataFrame(),
                chart=None,
                chart_type="none",
                analysis_metrics={},
                trace_steps=trace,
            )

        # STEP 2 - ANALYSE
        s2 = time.perf_counter()
        tables_str = ", ".join(plan.required_tables) if plan.required_tables else "auto-detected"
        cols_str = ", ".join(plan.required_columns[:6]) if plan.required_columns else "projected columns"
        analyse_detail = (
            f"Tables: [{tables_str}] • Key columns: [{cols_str}] • "
            f"Joins: {'Yes' if plan.requires_joins else 'No'} • Aggregation: {'Yes' if plan.requires_aggregation else 'No'}"
        )
        emit(2, "ANALYSE", "Database Schema Inspection", "completed", analyse_detail, s2)

        # STEP 3 - PLAN
        s3 = time.perf_counter()
        plan_steps = plan.execution_plan or ("Inspect schema relationships", "Construct SELECT query", "Execute read-only")
        emit(3, "PLAN", "Query Execution Planning", "completed", " → ".join(plan_steps), s3)

        # STEP 4 - GENERATE SQL
        s4 = time.perf_counter()
        generated_sql = plan.sql_query
        emit(4, "GENERATE_SQL", "SQL Query Generation", "completed", f"Generated SQLite query via {mode}.", s4)

        # STEP 5 - VALIDATE
        s5 = time.perf_counter()
        validation = validate_sql(generated_sql, allowed_tables=CONFIG.allowed_tables)
        if not validation.is_valid and CONFIG.has_llm_provider and mode.startswith(("Grok", "Groq")):
            # Safe single retry for LLM SQL validation errors
            try:
                repaired = self.llm_service.repair_sql(
                    question=question,
                    failed_sql=generated_sql,
                    error_message=validation.reason,
                    schema_prompt=schema_prompt,
                )
                generated_sql = repaired.sql_query
                validation = validate_sql(generated_sql, allowed_tables=CONFIG.allowed_tables)
            except LLMServiceError:
                pass

        if not validation.is_valid:
            emit(5, "VALIDATE", "Read-Only SQL Validation", "failed", validation.reason, s5)
            return AgentRunResult(
                question=question,
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                mode=mode,
                status="error",
                interpretation=plan.interpretation,
                required_tables=plan.required_tables,
                required_columns=plan.required_columns,
                execution_plan=plan_steps,
                generated_sql=generated_sql,
                tables_accessed=(),
                row_count=0,
                execution_ms=0.0,
                total_duration_ms=round((time.perf_counter() - overall_start) * 1000.0, 2),
                answer=f"Query blocked by security validator: {validation.reason}",
                dataframe=pd.DataFrame(),
                chart=None,
                chart_type="none",
                analysis_metrics={},
                trace_steps=trace,
                error_message=validation.reason,
            )

        emit(
            5,
            "VALIDATE",
            "Read-Only SQL Validation",
            "completed",
            f"AST verified SELECT-only • Tables: {', '.join(validation.tables_accessed)}",
            s5,
        )

        # STEP 6 - EXECUTE
        s6 = time.perf_counter()
        exec_result: QueryExecutionResult | None = None
        try:
            exec_result = execute_validated_sql(validation.normalized_sql)
        except DatabaseError as exc:
            if CONFIG.has_llm_provider and mode.startswith(("Grok", "Groq")):
                try:
                    repaired = self.llm_service.repair_sql(
                        question=question,
                        failed_sql=validation.normalized_sql,
                        error_message=str(exc),
                        schema_prompt=schema_prompt,
                    )
                    generated_sql = repaired.sql_query
                    exec_result = execute_validated_sql(generated_sql)
                except (LLMServiceError, DatabaseError) as retry_exc:
                    emit(6, "EXECUTE", "Read-Only Database Execution", "failed", str(retry_exc), s6)
                    return AgentRunResult(
                        question=question,
                        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        mode=mode,
                        status="error",
                        interpretation=plan.interpretation,
                        required_tables=plan.required_tables,
                        required_columns=plan.required_columns,
                        execution_plan=plan_steps,
                        generated_sql=generated_sql,
                        tables_accessed=validation.tables_accessed,
                        row_count=0,
                        execution_ms=0.0,
                        total_duration_ms=round((time.perf_counter() - overall_start) * 1000.0, 2),
                        answer=f"Database execution error: {retry_exc}",
                        dataframe=pd.DataFrame(),
                        chart=None,
                        chart_type="none",
                        analysis_metrics={},
                        trace_steps=trace,
                        error_message=str(retry_exc),
                    )
            else:
                emit(6, "EXECUTE", "Read-Only Database Execution", "failed", str(exc), s6)
                return AgentRunResult(
                    question=question,
                    timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    mode=mode,
                    status="error",
                    interpretation=plan.interpretation,
                    required_tables=plan.required_tables,
                    required_columns=plan.required_columns,
                    execution_plan=plan_steps,
                    generated_sql=validation.normalized_sql,
                    tables_accessed=validation.tables_accessed,
                    row_count=0,
                    execution_ms=0.0,
                    total_duration_ms=round((time.perf_counter() - overall_start) * 1000.0, 2),
                    answer=f"Database execution error: {exc}",
                    dataframe=pd.DataFrame(),
                    chart=None,
                    chart_type="none",
                    analysis_metrics={},
                    trace_steps=trace,
                    error_message=str(exc),
                )

        assert exec_result is not None
        emit(
            6,
            "EXECUTE",
            "Read-Only Database Execution",
            "completed",
            f"Fetched {exec_result.row_count} row(s) in {exec_result.execution_ms:.2f} ms.",
            s6,
        )

        # STEP 7 - VERIFY
        s7 = time.perf_counter()
        df = exec_result.dataframe
        if df.empty:
            verify_status = "warning"
            verify_detail = "Query succeeded with 0 matching records."
        else:
            null_cols = [c for c in df.columns if df[c].isna().any()]
            verify_status = "completed"
            verify_detail = (
                f"Verified {len(df)} non-empty row(s), {len(df.columns)} column(s)."
                + (f" Nulls present in: {', '.join(null_cols)}." if null_cols else " No null anomalies detected.")
            )
        emit(7, "VERIFY", "Result Integrity Verification", verify_status, verify_detail, s7)

        # STEP 8 - ANALYSE
        s8 = time.perf_counter()
        metrics, stats_summary = _compute_dataframe_insights(df)
        emit(8, "ANALYSE_RESULTS", "Data Aggregation & Insight Extraction", "completed", stats_summary.replace("\n", " | "), s8)

        # STEP 9 - RESPOND
        s9 = time.perf_counter()
        answer_text = ""
        # Keep name-only/list queries deterministic. An LLM summary can hide or
        # paraphrase the exact names the user requested, even when SQL is right.
        name_only_result = len(df.columns) == 1 and str(df.columns[0]).lower() in {
            "student_name", "teacher", "faculty_name", "full_name"
        }
        if CONFIG.has_llm_provider and mode.startswith(("Grok", "Groq")) and not df.empty and not name_only_result:
            try:
                sample_json = json.dumps(df.head(25).to_dict(orient="records"), default=str)
                answer_text = self.llm_service.synthesize_answer(
                    question=question,
                    interpretation=plan.interpretation,
                    sql_query=exec_result.sql,
                    row_count=exec_result.row_count,
                    stats_summary=stats_summary,
                    sample_records_json=sample_json,
                )
            except LLMServiceError:
                answer_text = ""

        if not answer_text:
            answer_text = _format_deterministic_answer(
                question=question,
                interpretation=plan.interpretation,
                df=df,
                metrics=metrics,
                truncated=exec_result.truncated,
            )

        emit(9, "RESPOND", "Grounded Response Synthesis", "completed", "Generated answer backed strictly by executed query records.", s9)

        # STEP 10 - VISUALISE
        s10 = time.perf_counter()
        chart, chosen_chart_type = build_agent_chart(
            df=df,
            preferred_type=plan.recommended_chart,
            title=plan.interpretation,
        )
        vis_detail = (
            f"Generated interactive Plotly '{chosen_chart_type}' visualization."
            if chart is not None
            else "Tabular view selected (no multi-row chartable series)."
        )
        emit(10, "VISUALISE", "Dynamic Chart Selection", "completed", vis_detail, s10)

        # Update session conversation context
        student_ids: tuple[str, ...] = ()
        if "student_id" in df.columns and not df.empty:
            student_ids = tuple(str(x) for x in df["student_id"].dropna().unique().tolist())

        course_ids: tuple[str, ...] = ()
        if "course_id" in df.columns and not df.empty:
            course_ids = tuple(str(x) for x in df["course_id"].dropna().unique().tolist())

        departments: tuple[str, ...] = ()
        if "department" in df.columns and not df.empty:
            departments = tuple(str(x) for x in df["department"].dropna().unique().tolist())

        admission_years: tuple[int, ...] = ()
        if "admission_year" in df.columns and not df.empty:
            admission_years = tuple(
                int(x) for x in df["admission_year"].dropna().unique().tolist()
            )

        context_manager.add_turn(
            ConversationTurn(
                question=question,
                interpretation=plan.interpretation,
                sql=exec_result.sql,
                tables_accessed=exec_result.tables_accessed,
                row_count=exec_result.row_count,
                student_ids=student_ids,
                course_ids=course_ids,
                departments=departments,
                admission_years=admission_years,
                answer_summary=answer_text,
                columns=tuple(str(c) for c in df.columns),
            )
        )

        return AgentRunResult(
            question=question,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            mode=mode,
            status="completed",
            interpretation=plan.interpretation,
            required_tables=plan.required_tables or exec_result.tables_accessed,
            required_columns=plan.required_columns,
            execution_plan=plan_steps,
            generated_sql=exec_result.sql,
            tables_accessed=exec_result.tables_accessed,
            row_count=exec_result.row_count,
            execution_ms=exec_result.execution_ms,
            total_duration_ms=round((time.perf_counter() - overall_start) * 1000.0, 2),
            answer=answer_text,
            dataframe=df,
            chart=chart,
            chart_type=chosen_chart_type,
            analysis_metrics=metrics,
            trace_steps=trace,
        )
