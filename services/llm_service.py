"""Groq LLM integration for natural-language understanding, SQL planning, and synthesis."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from config import CONFIG, logger


class LLMServiceError(Exception):
    """Raised when Groq LLM call fails or cannot return valid structured output."""


@dataclass(frozen=True)
class LLMQueryPlan:
    """Structured plan returned by the Groq LLM."""

    needs_clarification: bool
    clarification_question: str
    is_supported: bool
    unsupported_reason: str
    interpretation: str
    required_tables: tuple[str, ...]
    required_columns: tuple[str, ...]
    requires_joins: bool
    requires_aggregation: bool
    execution_plan: tuple[str, ...]
    sql_query: str
    expected_result: str
    recommended_chart: str
    model_used: str


SYSTEM_PROMPT = """You are the Autonomous University Intelligence Agent for Alliance University (YANTRIX 2026).
Your job is to understand natural-language questions about the university SQLite database, plan the query carefully, and output a strictly read-only SQLite SELECT query.

SECURITY & ACCURACY RULES:
1. Generate ONLY a single read-only SQLite SELECT statement (CTEs with WITH ... SELECT are allowed).
2. NEVER generate INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, REPLACE, PRAGMA, ATTACH, DETACH, or multiple statements.
3. ONLY reference the exact tables and columns in the provided schema.
4. NEVER fabricate numbers or records.
5. Respect one-to-many cardinalities! Each student has 1 row in students and 1 row in fee_payments, but 3 rows in enrollments, attendance, and assessments. Use CTEs pre-aggregated by student_id or course_id before joining multiple fact tables so totals and averages are never inflated.
6. If the user's question is ambiguous or missing critical criteria (and cannot be resolved from conversation context), set needs_clarification=true and ask a concise clarifying question.
7. If the user's question is completely unrelated to the university database (e.g., weather, jokes, general coding, external news), set is_supported=false and explain briefly why.
8. For follow-up questions ("which of them...", "filter those by MCA", etc.), use the prior conversation context (SQL or retrieved student_ids/departments) to construct an accurate new SQL query.

Return ONLY valid JSON matching this exact schema:
{
  "needs_clarification": false,
  "clarification_question": "",
  "is_supported": true,
  "unsupported_reason": "",
  "interpretation": "Clear 1-2 sentence interpretation of the user request",
  "required_tables": ["table1"],
  "required_columns": ["table1.col1"],
  "requires_joins": false,
  "requires_aggregation": false,
  "execution_plan": ["Step 1 ...", "Step 2 ..."],
  "sql_query": "SELECT ...",
  "expected_result": "Description of expected output columns and granularity",
  "recommended_chart": "bar|pie|scatter|histogram|table|metric"
}
"""


def check_llm_status() -> tuple[bool, str]:
    """Return connection readiness status without revealing any secret values."""
    if not CONFIG.has_groq_key:
        return False, "Fallback Mode (GROQ_API_KEY not configured)"
    try:
        import groq  # noqa: F401
    except ImportError:
        return False, "Fallback Mode (groq package not installed)"
    return True, f"Groq Connected ({CONFIG.groq_model})"


class GroqLLMService:
    """Wrapper around Groq Chat Completions for structured NL-to-SQL and insight narration."""

    def __init__(self) -> None:
        self._client = None

    def _get_client(self):
        if not CONFIG.has_groq_key:
            raise LLMServiceError("GROQ_API_KEY is not configured in environment.")
        if self._client is None:
            from groq import Groq

            self._client = Groq(api_key=CONFIG.groq_api_key, timeout=20.0)
        return self._client

    def _call_json_completion(self, messages: list[dict[str, str]]) -> tuple[dict[str, Any], str]:
        client = self._get_client()
        models_to_try = [CONFIG.groq_model]
        if CONFIG.groq_fallback_model and CONFIG.groq_fallback_model != CONFIG.groq_model:
            models_to_try.append(CONFIG.groq_fallback_model)

        last_exc: Exception | None = None
        for model_name in models_to_try:
            try:
                response = client.chat.completions.create(
                    model=model_name,
                    messages=messages,
                    temperature=0.1,
                    max_tokens=1400,
                    response_format={"type": "json_object"},
                )
                content = response.choices[0].message.content or "{}"
                parsed = json.loads(content)
                return parsed, model_name
            except Exception as exc:
                # Never log API keys or full headers.
                logger.warning("Groq call failed on model %s: %s", model_name, type(exc).__name__)
                last_exc = exc

        raise LLMServiceError(
            f"Groq AI service unavailable ({type(last_exc).__name__ if last_exc else 'Unknown error'})."
        )

    def plan_query(
        self,
        question: str,
        schema_prompt: str,
        context_prompt: str,
    ) -> LLMQueryPlan:
        """Ask Groq LLM to interpret the question, plan execution, and generate SQL."""
        user_prompt = (
            f"{schema_prompt}\n\n"
            f"{context_prompt}\n\n"
            f"USER QUESTION:\n{question}\n\n"
            "Generate the structured JSON plan and SQLite SELECT query."
        )
        data, model_used = self._call_json_completion(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ]
        )
        return LLMQueryPlan(
            needs_clarification=bool(data.get("needs_clarification", False)),
            clarification_question=str(data.get("clarification_question", "")).strip(),
            is_supported=bool(data.get("is_supported", True)),
            unsupported_reason=str(data.get("unsupported_reason", "")).strip(),
            interpretation=str(data.get("interpretation", "")).strip()
            or f"Analyze university records for: {question}",
            required_tables=tuple(str(t) for t in (data.get("required_tables") or [])),
            required_columns=tuple(str(c) for c in (data.get("required_columns") or [])),
            requires_joins=bool(data.get("requires_joins", False)),
            requires_aggregation=bool(data.get("requires_aggregation", False)),
            execution_plan=tuple(str(s) for s in (data.get("execution_plan") or [])),
            sql_query=str(data.get("sql_query", "")).strip(),
            expected_result=str(data.get("expected_result", "")).strip(),
            recommended_chart=str(data.get("recommended_chart", "table")).strip().lower(),
            model_used=model_used,
        )

    def repair_sql(
        self,
        question: str,
        failed_sql: str,
        error_message: str,
        schema_prompt: str,
    ) -> LLMQueryPlan:
        """Attempt one safe SQL self-correction when validation or execution fails."""
        repair_prompt = (
            f"{schema_prompt}\n\n"
            f"ORIGINAL USER QUESTION:\n{question}\n\n"
            f"PREVIOUS SQL THAT FAILED:\n{failed_sql}\n\n"
            f"ERROR MESSAGE:\n{error_message}\n\n"
            "Fix the SQL query so it is a valid, strictly read-only SQLite SELECT statement "
            "referencing only allowlisted tables and exact column names. Return the complete JSON object."
        )
        data, model_used = self._call_json_completion(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": repair_prompt},
            ]
        )
        return LLMQueryPlan(
            needs_clarification=bool(data.get("needs_clarification", False)),
            clarification_question=str(data.get("clarification_question", "")).strip(),
            is_supported=bool(data.get("is_supported", True)),
            unsupported_reason=str(data.get("unsupported_reason", "")).strip(),
            interpretation=str(data.get("interpretation", "")).strip() or question,
            required_tables=tuple(str(t) for t in (data.get("required_tables") or [])),
            required_columns=tuple(str(c) for c in (data.get("required_columns") or [])),
            requires_joins=bool(data.get("requires_joins", False)),
            requires_aggregation=bool(data.get("requires_aggregation", False)),
            execution_plan=tuple(str(s) for s in (data.get("execution_plan") or [])),
            sql_query=str(data.get("sql_query", "")).strip(),
            expected_result=str(data.get("expected_result", "")).strip(),
            recommended_chart=str(data.get("recommended_chart", "table")).strip().lower(),
            model_used=model_used,
        )

    def synthesize_answer(
        self,
        question: str,
        interpretation: str,
        sql_query: str,
        row_count: int,
        stats_summary: str,
        sample_records_json: str,
    ) -> str:
        """Generate a grounded natural-language summary strictly from retrieved database facts."""
        if not CONFIG.has_groq_key:
            raise LLMServiceError("GROQ_API_KEY missing.")

        client = self._get_client()
        prompt = (
            "Summarize the database query results clearly for a university administrator.\n"
            "RULES:\n"
            "- Only cite numbers, names, IDs, and facts present in the provided stats and sample records.\n"
            "- Never invent missing records or extrapolate beyond the retrieved data.\n"
            "- Keep the answer concise, structured with bullet points where helpful, and insightful.\n\n"
            f"Question: {question}\n"
            f"Interpretation: {interpretation}\n"
            f"Executed SQL: {sql_query}\n"
            f"Total Rows Returned: {row_count}\n"
            f"Computed Statistics:\n{stats_summary}\n"
            f"Sample Records (JSON):\n{sample_records_json}\n"
        )
        try:
            response = client.chat.completions.create(
                model=CONFIG.groq_model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a factual university data analyst. Never fabricate data.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.15,
                max_tokens=500,
            )
            return (response.choices[0].message.content or "").strip()
        except Exception as exc:
            logger.warning("Groq answer synthesis failed (%s); using deterministic grounded summary.", type(exc).__name__)
            raise LLMServiceError(f"Synthesis unavailable: {type(exc).__name__}") from exc
