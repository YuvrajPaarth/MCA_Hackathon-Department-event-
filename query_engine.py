"""Local schema-aware NL-to-SQL query planner (used when Groq API is unavailable)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from services.context_manager import ContextManager, ConversationTurn
from services.schema_service import DatabaseSchemaSnapshot


@dataclass(frozen=True)
class FallbackQueryPlan:
    """Structured query plan produced deterministically from schema + NL patterns."""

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


UNIVERSITY_DOMAIN_KEYWORDS = (
    "student",
    "students",
    "course",
    "courses",
    "subject",
    "subjects",
    "department",
    "departments",
    "bca",
    "mca",
    "bsc",
    "data science",
    "semester",
    "sem",
    "attendance",
    "present",
    "absent",
    "classes",
    "fee",
    "fees",
    "payment",
    "payments",
    "balance",
    "pending",
    "paid",
    "partial",
    "due",
    "assessment",
    "assessments",
    "mark",
    "marks",
    "exam",
    "internal",
    "assignment",
    "score",
    "scores",
    "grade",
    "performance",
    "faculty",
    "professor",
    "teacher",
    "instructor",
    "enrollment",
    "enrollments",
    "enrolled",
    "admission",
    "email",
    "at-risk",
    "at risk",
    "risk",
    "top",
    "highest",
    "lowest",
    "average",
    "avg",
    "compare",
    "comparison",
    "count",
    "how many",
    "list",
    "show",
    "find",
    "which",
    "who",
    "total",
    "them",
    "those",
    "these",
)

WRITE_REQUEST_PATTERN = re.compile(
    r"\b(?:delete|remove|drop|update|insert|add|change|modify|edit|create|replace|truncate|wipe|clear)\b",
    flags=re.IGNORECASE,
)


def _is_write_attempt(question: str) -> bool:
    """Recognize requests to change data before trying to plan a read query."""
    return bool(WRITE_REQUEST_PATTERN.search(question))


def _extract_department(question: str, snapshot: DatabaseSchemaSnapshot) -> str | None:
    q = question.lower()
    if "bsc" in q or "b.sc" in q or "data science" in q:
        return "BSc Data Science"
    if re.search(r"\bmca\b", q):
        return "MCA"
    if re.search(r"\bbca\b", q):
        return "BCA"
    for dept in snapshot.departments:
        if dept.lower() in q:
            return dept
    return None


def _extract_semester(question: str) -> int | None:
    match = re.search(r"\bsem(?:ester)?\s*(\d+)\b", question, flags=re.IGNORECASE)
    if match:
        return int(match.group(1))
    return None


def _extract_admission_year(question: str) -> int | None:
    """Extract a requested student admission year without confusing it with course years."""
    q = question.lower()
    if not re.search(r"\b(?:joined|join|admitted|admission|cohort)\b", q):
        return None
    match = re.search(r"\b(20\d{2})\b", q)
    return int(match.group(1)) if match else None


def _extract_threshold(question: str, default_val: float) -> float:
    pct_match = re.search(r"(\d+(?:\.\d+)?)\s*%", question)
    if pct_match:
        return float(pct_match.group(1))
    cmp_match = re.search(
        r"(?:below|under|less than|above|over|greater than|>=|<=|<|>)\s*(\d+(?:\.\d+)?)",
        question,
        flags=re.IGNORECASE,
    )
    if cmp_match:
        return float(cmp_match.group(1))
    return default_val


def _extract_marks_threshold(question: str, default_val: float = 50.0) -> float:
    """Extract a threshold that is explicitly attached to marks/performance wording."""
    match = re.search(
        r"(?:marks?|performance|exam(?:ination)?|scores?|grades?)\s*"
        r"(?:is|are)?\s*(?:below|under|less than|above|over|greater than|>=|<=|<|>)\s*"
        r"(\d+(?:\.\d+)?)",
        question,
        flags=re.IGNORECASE,
    )
    return float(match.group(1)) if match else default_val


def _extract_component_condition(
    question: str,
    component_terms: tuple[str, ...],
) -> tuple[str, float] | None:
    """Extract a comparison attached to internal or external/exam marks."""
    terms = "(?:" + "|".join(re.escape(term) for term in component_terms) + ")"
    operators = r"(?:more than|greater than|above|over|at least|>=|>|less than|below|under|at most|<=|<)"
    number = r"(\d+(?:\.\d+)?)"
    # Support both “internal marks above 25” and “above 25 in internals”.
    patterns = (
        rf"{terms}\s*(?:marks?|scores?)?\s*(?:is|are)?\s*{operators}\s*{number}",
        rf"{operators}\s*{number}\s*(?:marks?|scores?)?\s*(?:in|for|of)\s*{terms}",
    )
    for pattern in patterns:
        match = re.search(pattern, question, flags=re.IGNORECASE)
        if not match:
            continue
        phrase = match.group(0).lower()
        value = float(match.group(1))
        operator = "<=" if any(token in phrase for token in ("at most", "<=", " less ")) else "<" if any(token in phrase for token in ("less than", "below", "under", "<")) else ">=" if any(token in phrase for token in ("at least", ">=")) else ">"
        return operator, value
    return None


def is_component_assessment_question(question: str) -> bool:
    """Identify questions that need exact internal/external mark predicates."""
    q = question.lower()
    has_internal = bool(re.search(r"\binternals?\b|\binternal\s+marks?\b", q))
    has_external = bool(re.search(r"\bexternals?\b|\bexternal\s+marks?\b|\bexams?\b|\bexam\s+marks?\b", q))
    has_comparison = any(term in q for term in ("more than", "less than", "above", "below", ">", "<", "greater than", "under", "over"))
    has_result_pair = any(term in q for term in ("failed", "fail", "did not pass")) and any(
        term in q for term in ("passed", "pass", "cleared")
    )
    return has_internal and has_external and (has_comparison or has_result_pair)


def _has_pending_fee_intent(question: str) -> bool:
    q = question.lower()
    return any(word in q for word in ("outstanding", "pending", "unpaid", "partial", "due", "owe"))


def _has_performance_intent(question: str) -> bool:
    q = question.lower()
    return any(
        word in q
        for word in (
            "performance",
            "mark",
            "exam",
            "score",
            "grade",
            "at-risk",
            "at risk",
            "low academic",
        )
    )


def _extract_limit(question: str, default_limit: int = 10) -> int:
    match = re.search(r"\btop\s+(\d+)\b", question, flags=re.IGNORECASE)
    if match:
        return max(1, min(100, int(match.group(1))))
    return default_limit


def _extract_student_id(question: str) -> str | None:
    match = re.search(r"\b(U\d{4})\b", question, flags=re.IGNORECASE)
    return match.group(1).upper() if match else None


def _handle_followup(
    question: str,
    last_turn: ConversationTurn,
    snapshot: DatabaseSchemaSnapshot,
) -> FallbackQueryPlan | None:
    """Resolve follow-up queries using prior retrieved student_ids or SQL context."""
    q = question.lower().strip()
    dept = _extract_department(question, snapshot)
    sem = _extract_semester(question)

    if last_turn.student_ids:
        id_list = ", ".join(f"'{sid}'" for sid in last_turn.student_ids[:400])
        conditions = [f"s.student_id IN ({id_list})"]
        desc_parts = ["prior matching students"]

        if dept:
            conditions.append(f"s.department = '{dept}'")
            desc_parts.append(f"department = {dept}")
        if sem is not None:
            conditions.append(f"s.semester = {sem}")
            desc_parts.append(f"semester = {sem}")

        if "paid" in q and "partial" not in q and "pending" not in q and "outstanding" not in q:
            conditions.append("fp.payment_status = 'Paid'")
            desc_parts.append("payment_status = Paid")
        elif "partial" in q or "pending" in q or "outstanding" in q or "unpaid" in q:
            conditions.append("(fp.total_fees - fp.amount_paid) > 0")
            desc_parts.append("pending fee balance > 0")

        where_clause = " AND ".join(conditions)

        if "how many" in q or "count" in q:
            if dept or sem is not None or "paid" in q or "pending" in q:
                sql = (
                    "SELECT COUNT(*) AS matching_students, s.department "
                    "FROM students s "
                    "LEFT JOIN fee_payments fp ON s.student_id = fp.student_id "
                    f"WHERE {where_clause} "
                    "GROUP BY s.department ORDER BY matching_students DESC"
                )
            else:
                sql = (
                    "SELECT s.department, COUNT(*) AS student_count "
                    "FROM students s "
                    "LEFT JOIN fee_payments fp ON s.student_id = fp.student_id "
                    f"WHERE {where_clause} "
                    "GROUP BY s.department ORDER BY student_count DESC"
                )
            return FallbackQueryPlan(
                needs_clarification=False,
                clarification_question="",
                is_supported=True,
                unsupported_reason="",
                interpretation=f"Count follow-up subset ({', '.join(desc_parts)}) from the previous result.",
                required_tables=("students", "fee_payments"),
                required_columns=("students.student_id", "students.department"),
                requires_joins=True,
                requires_aggregation=True,
                execution_plan=(
                    "Scope to student_ids returned in the previous conversation turn",
                    "Apply follow-up filters and aggregate counts by department",
                ),
                sql_query=sql,
                expected_result="Count of prior matching students grouped by department.",
                recommended_chart="bar",
            )

        sql = (
            "WITH att_summary AS ("
            "  SELECT student_id, ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS attendance_pct "
            "  FROM attendance GROUP BY student_id"
            "), mark_summary AS ("
            "  SELECT student_id, ROUND(AVG(internal_marks + exam_marks), 2) AS avg_total_marks, "
            "  ROUND(AVG(exam_marks), 2) AS avg_exam_marks "
            "  FROM assessments GROUP BY student_id"
            ") "
            "SELECT s.student_id, s.full_name, s.department, s.semester, "
            "a.attendance_pct, m.avg_total_marks, m.avg_exam_marks, "
            "fp.total_fees, fp.amount_paid, (fp.total_fees - fp.amount_paid) AS pending_balance, fp.payment_status "
            "FROM students s "
            "LEFT JOIN att_summary a ON s.student_id = a.student_id "
            "LEFT JOIN mark_summary m ON s.student_id = m.student_id "
            "LEFT JOIN fee_payments fp ON s.student_id = fp.student_id "
            f"WHERE {where_clause} "
            "ORDER BY s.student_id"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=f"Filter previous result set ({', '.join(desc_parts)}).",
            required_tables=("students", "attendance", "assessments", "fee_payments"),
            required_columns=(
                "students.student_id",
                "students.full_name",
                "students.department",
                "attendance.classes_attended",
                "assessments.exam_marks",
                "fee_payments.total_fees",
            ),
            requires_joins=True,
            requires_aggregation=True,
            execution_plan=(
                "Carry forward student_ids from prior turn context",
                "Pre-aggregate attendance and marks per student via CTEs",
                "Filter by follow-up criteria and return complete student profile",
            ),
            sql_query=sql,
            expected_result="Filtered student records from prior turn with attendance, marks, and fee status.",
            recommended_chart="table",
        )

    # Aggregate cohort results do not contain individual IDs, but their admission-year
    # dimension is enough to resolve a subsequent "those students" follow-up safely.
    if last_turn.admission_years:
        if len(last_turn.admission_years) != 1:
            return FallbackQueryPlan(
                needs_clarification=True,
                clarification_question=(
                    "The previous result includes multiple admission years. Please name the "
                    "cohort you want to explore (for example, students admitted in 2024)."
                ),
                is_supported=True,
                unsupported_reason="",
                interpretation="Follow-up cohort reference is ambiguous.",
                required_tables=("students",),
                required_columns=("students.admission_year",),
                requires_joins=False,
                requires_aggregation=False,
                execution_plan=(),
                sql_query="",
                expected_result="",
                recommended_chart="table",
            )

        admission_year = last_turn.admission_years[0]
        conditions = [f"s.admission_year = {admission_year}"]
        desc_parts = [f"students admitted in {admission_year} from the previous result"]
        if dept:
            conditions.append(f"s.department = '{dept}'")
            desc_parts.append(f"department = {dept}")
        if sem is not None:
            conditions.append(f"s.semester = {sem}")
            desc_parts.append(f"semester = {sem}")
        if _has_pending_fee_intent(q):
            conditions.append("(fp.total_fees - fp.amount_paid) > 0")
            desc_parts.append("pending fee balance > 0")
        elif "paid" in q:
            conditions.append("fp.payment_status = 'Paid'")
            desc_parts.append("payment_status = Paid")

        where_clause = " AND ".join(conditions)
        sql = (
            "WITH att_summary AS ("
            "  SELECT student_id, ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS attendance_pct "
            "  FROM attendance GROUP BY student_id"
            "), mark_summary AS ("
            "  SELECT student_id, ROUND(AVG(internal_marks + exam_marks), 2) AS avg_total_marks "
            "  FROM assessments GROUP BY student_id"
            ") "
            "SELECT s.student_id, s.full_name, s.department, s.semester, s.admission_year, "
            "a.attendance_pct, m.avg_total_marks, fp.total_fees, fp.amount_paid, "
            "(fp.total_fees - fp.amount_paid) AS pending_balance, fp.payment_status "
            "FROM students s "
            "LEFT JOIN att_summary a ON s.student_id = a.student_id "
            "LEFT JOIN mark_summary m ON s.student_id = m.student_id "
            "LEFT JOIN fee_payments fp ON s.student_id = fp.student_id "
            f"WHERE {where_clause} "
            "ORDER BY s.student_id"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=f"Explore {', '.join(desc_parts)}.",
            required_tables=("students", "attendance", "assessments", "fee_payments"),
            required_columns=(
                "students.student_id",
                "students.admission_year",
                "attendance.classes_attended",
                "assessments.exam_marks",
                "fee_payments.amount_paid",
            ),
            requires_joins=True,
            requires_aggregation=True,
            execution_plan=(
                "Carry the admission-year context forward from the previous result",
                "Pre-aggregate attendance and marks per student via CTEs",
                "Return matching student records with fee status",
            ),
            sql_query=sql,
            expected_result="Student records from the prior admission cohort.",
            recommended_chart="table",
        )

    return None


def build_fallback_query_plan(
    question: str,
    snapshot: DatabaseSchemaSnapshot,
    context_manager: ContextManager,
) -> FallbackQueryPlan:
    """Parse NL question against real inspected schema and construct a read-only SQLite query."""
    raw = (question or "").strip()
    q = raw.lower()

    if len(q) < 3:
        return FallbackQueryPlan(
            needs_clarification=True,
            clarification_question="Please enter a complete question about Alliance University students, courses, attendance, assessments, or fee payments.",
            is_supported=True,
            unsupported_reason="",
            interpretation="Input too short to determine intent.",
            required_tables=(),
            required_columns=(),
            requires_joins=False,
            requires_aggregation=False,
            execution_plan=(),
            sql_query="",
            expected_result="",
            recommended_chart="table",
        )

    if _is_write_attempt(raw):
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=False,
            unsupported_reason=(
                "This assistant has strictly read-only access to the university database and "
                "cannot create, edit, or delete records. I can only retrieve and analyse data."
            ),
            interpretation="Write request blocked by the read-only data-access policy.",
            required_tables=(),
            required_columns=(),
            requires_joins=False,
            requires_aggregation=False,
            execution_plan=("Reject requested write operation",),
            sql_query="",
            expected_result="",
            recommended_chart="table",
        )

    # Check if totally out-of-domain
    is_followup = context_manager.is_followup(raw)
    has_domain_term = any(kw in q for kw in UNIVERSITY_DOMAIN_KEYWORDS) or bool(_extract_student_id(raw))
    if not has_domain_term and not is_followup:
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=False,
            unsupported_reason=(
                "This question does not appear to relate to the Alliance University database "
                "(students, courses, enrollments, attendance, assessments, or fee_payments)."
            ),
            interpretation="Out-of-domain request relative to the university schema.",
            required_tables=(),
            required_columns=(),
            requires_joins=False,
            requires_aggregation=False,
            execution_plan=(),
            sql_query="",
            expected_result="",
            recommended_chart="table",
        )

    # Ambiguous single-word or vague requests
    if q in {"students", "courses", "fees", "attendance", "marks", "help", "show data", "analyze"}:
        return FallbackQueryPlan(
            needs_clarification=True,
            clarification_question=(
                f"Could you clarify what you would like to see regarding '{raw}'? "
                "For example, specify a department (BCA, MCA, BSc Data Science), a threshold (e.g., attendance below 75%), or a metric (average marks, pending fees)."
            ),
            is_supported=True,
            unsupported_reason="",
            interpretation="Request is underspecified and needs clarification.",
            required_tables=(),
            required_columns=(),
            requires_joins=False,
            requires_aggregation=False,
            execution_plan=(),
            sql_query="",
            expected_result="",
            recommended_chart="table",
        )

    # Try follow-up resolution first
    if is_followup and context_manager.last_turn is not None:
        followup_plan = _handle_followup(raw, context_manager.last_turn, snapshot)
        if followup_plan is not None:
            return followup_plan

    dept = _extract_department(raw, snapshot)
    sem = _extract_semester(raw)
    student_id = _extract_student_id(raw)
    admission_year = _extract_admission_year(raw)

    # 1. Specific student lookup by ID
    if student_id:
        sql = (
            "WITH att AS ("
            "  SELECT student_id, ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS attendance_pct "
            "  FROM attendance WHERE student_id = '{sid}' GROUP BY student_id"
            "), assess AS ("
            "  SELECT student_id, ROUND(AVG(internal_marks), 2) AS avg_internal, "
            "  ROUND(AVG(exam_marks), 2) AS avg_exam, ROUND(AVG(assignment_score), 2) AS avg_assignment "
            "  FROM assessments WHERE student_id = '{sid}' GROUP BY student_id"
            ") "
            "SELECT s.student_id, s.full_name, s.department, s.semester, s.email, s.admission_year, "
            "a.attendance_pct, m.avg_internal, m.avg_exam, m.avg_assignment, "
            "fp.total_fees, fp.amount_paid, (fp.total_fees - fp.amount_paid) AS pending_balance, fp.payment_status "
            "FROM students s "
            "LEFT JOIN att a ON s.student_id = a.student_id "
            "LEFT JOIN assess m ON s.student_id = m.student_id "
            "LEFT JOIN fee_payments fp ON s.student_id = fp.student_id "
            "WHERE s.student_id = '{sid}'"
        ).format(sid=student_id)
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=f"Retrieve complete academic, attendance, and fee profile for student {student_id}.",
            required_tables=("students", "attendance", "assessments", "fee_payments"),
            required_columns=("students.student_id", "students.full_name", "fee_payments.payment_status"),
            requires_joins=True,
            requires_aggregation=True,
            execution_plan=(
                f"Aggregate attendance and assessment metrics for {student_id}",
                "Join student metadata and fee payment record",
            ),
            sql_query=sql,
            expected_result=f"Profile record for student {student_id}.",
            recommended_chart="table",
        )

    # 1b. Admission cohort questions. The year filter is carried into the SQL instead
    # of falling through to the broad department/enrollment fallback.
    if admission_year is not None:
        if "how many" in q or "count" in q or "number of" in q:
            sql = (
                "SELECT admission_year, COUNT(*) AS student_count "
                "FROM students "
                f"WHERE admission_year = {admission_year} "
                "GROUP BY admission_year"
            )
            expected_result = "Student count for the requested admission cohort."
            interpretation = f"Count students admitted in {admission_year}."
            recommended_chart = "metric"
            requires_aggregation = True
        else:
            dept_filter = f"AND department = '{dept}'" if dept else ""
            sem_filter = f"AND semester = {sem}" if sem is not None else ""
            sql = (
                "SELECT student_id, full_name, department, semester, email, admission_year "
                "FROM students "
                f"WHERE admission_year = {admission_year} {dept_filter} {sem_filter} "
                "ORDER BY student_id"
            )
            expected_result = "Student records for the requested admission cohort."
            interpretation = f"List students admitted in {admission_year}."
            recommended_chart = "table"
            requires_aggregation = False
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=interpretation,
            required_tables=("students",),
            required_columns=("students.student_id", "students.admission_year", "students.department"),
            requires_joins=False,
            requires_aggregation=requires_aggregation,
            execution_plan=(
                "Filter the students table by the requested admission year",
                "Aggregate the cohort count" if requires_aggregation else "Return matching student records",
            ),
            sql_query=sql,
            expected_result=expected_result,
            recommended_chart=recommended_chart,
        )

    # 1c. Cross-domain attendance and fee requests need both predicates in one
    # query. This must run before the generic attendance branch below.
    has_attendance_request = "attendance" in q or "classes attended" in q
    has_fee_request = any(
        word in q
        for word in ("fee", "fees", "balance", "pending", "outstanding", "paid", "payment", "due")
    )
    if has_attendance_request and has_fee_request:
        attendance_threshold = _extract_threshold(question, 75.0)
        attendance_is_above = any(
            word in q for word in ("above", "over", "greater than", "more than", ">=")
        )
        attendance_operator = ">=" if attendance_is_above else "<"
        include_performance = _has_performance_intent(q)
        filters = [f"a.attendance_pct {attendance_operator} {attendance_threshold}"]
        if _has_pending_fee_intent(q):
            filters.append("(fp.total_fees - fp.amount_paid) > 0")
        elif "paid" in q:
            filters.append("fp.payment_status = 'Paid'")
        if dept:
            filters.append(f"s.department = '{dept}'")
        if sem is not None:
            filters.append(f"s.semester = {sem}")

        performance_cte = ""
        performance_join = ""
        performance_columns = ""
        if include_performance:
            marks_threshold = _extract_marks_threshold(question)
            filters.append(f"p.avg_total_marks < {marks_threshold}")
            performance_cte = (
                "), perf AS ("
                "  SELECT student_id, ROUND(AVG(internal_marks + exam_marks), 2) AS avg_total_marks, "
                "  ROUND(AVG(exam_marks), 2) AS avg_exam_marks "
                "  FROM assessments GROUP BY student_id"
            )
            performance_join = "JOIN perf p ON s.student_id = p.student_id "
            performance_columns = "p.avg_total_marks, p.avg_exam_marks, "

        sql = (
            "WITH att AS ("
            "  SELECT student_id, ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS attendance_pct "
            "  FROM attendance GROUP BY student_id"
            f"{performance_cte} "
            ") "
            "SELECT s.student_id, s.full_name, s.department, s.semester, a.attendance_pct, "
            f"{performance_columns}"
            "fp.total_fees, fp.amount_paid, (fp.total_fees - fp.amount_paid) AS pending_balance, fp.payment_status "
            "FROM students s "
            "JOIN att a ON s.student_id = a.student_id "
            f"{performance_join}"
            "JOIN fee_payments fp ON s.student_id = fp.student_id "
            f"WHERE {' AND '.join(filters)} "
            f"ORDER BY a.attendance_pct {'DESC' if attendance_is_above else 'ASC'}, pending_balance DESC, s.student_id"
        )
        interpretation = (
            f"Find students with attendance {attendance_operator} {attendance_threshold}% "
            "and the requested fee condition."
        )
        if include_performance:
            interpretation = (
                f"Find students with attendance {attendance_operator} {attendance_threshold}%, "
                f"average total marks below {_extract_marks_threshold(question)}, and the requested fee condition."
            )
        required_tables = ("students", "attendance", "fee_payments")
        if include_performance:
            required_tables = (*required_tables, "assessments")
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=interpretation,
            required_tables=required_tables,
            required_columns=(
                "students.student_id",
                "attendance.classes_attended",
                "fee_payments.total_fees",
                "fee_payments.amount_paid",
            ),
            requires_joins=True,
            requires_aggregation=True,
            execution_plan=(
                "Aggregate attendance per student via a CTE",
                "Join each student to the one-to-one fee payment record",
                "Apply all requested attendance, fee, and optional performance filters",
            ),
            sql_query=sql,
            expected_result="Student records satisfying every requested cross-domain condition.",
            recommended_chart="scatter" if include_performance else "bar",
        )

    # 2. Combined low attendance AND low academic performance
    if has_attendance_request and _has_performance_intent(q):
        att_thresh = _extract_threshold(question, 75.0)
        marks_thresh = _extract_marks_threshold(question)
        dept_filter = f"AND s.department = '{dept}'" if dept else ""
        sql = (
            "WITH att AS ("
            "  SELECT student_id, ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS attendance_pct "
            "  FROM attendance GROUP BY student_id"
            "), perf AS ("
            "  SELECT student_id, ROUND(AVG(internal_marks + exam_marks), 2) AS avg_total_marks, "
            "  ROUND(AVG(exam_marks), 2) AS avg_exam_marks, ROUND(AVG(assignment_score), 2) AS avg_assignment_score "
            "  FROM assessments GROUP BY student_id"
            ") "
            "SELECT s.student_id, s.full_name, s.department, s.semester, "
            "a.attendance_pct, p.avg_total_marks, p.avg_exam_marks, p.avg_assignment_score "
            "FROM students s "
            "JOIN att a ON s.student_id = a.student_id "
            "JOIN perf p ON s.student_id = p.student_id "
            f"WHERE a.attendance_pct < {att_thresh} AND p.avg_total_marks < {marks_thresh} {dept_filter} "
            "ORDER BY a.attendance_pct ASC, p.avg_total_marks ASC"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=(
                f"Identify at-risk students with overall attendance below {att_thresh}% "
                f"and average total marks (internal + exam) below {marks_thresh}."
            ),
            required_tables=("students", "attendance", "assessments"),
            required_columns=(
                "students.student_id",
                "students.full_name",
                "attendance.classes_attended",
                "attendance.total_classes",
                "assessments.internal_marks",
                "assessments.exam_marks",
            ),
            requires_joins=True,
            requires_aggregation=True,
            execution_plan=(
                "Compute per-student overall attendance percentage via CTE",
                "Compute per-student average total and exam marks via CTE",
                f"Join with students and filter attendance < {att_thresh}% AND avg_total_marks < {marks_thresh}",
            ),
            sql_query=sql,
            expected_result="List of students facing both low attendance and low academic marks.",
            recommended_chart="scatter",
        )

    # 2b. Component-level pass/fail questions. The SQLite schema stores marks,
    # not a pass/fail flag, so use transparent 50% component thresholds:
    # internal 15/30 and external (exam) 35/70.
    internal_result_intent = bool(re.search(r"(?:fail|failed|did not pass).{0,45}(?:internal|internals)", q))
    external_result_intent = bool(re.search(r"(?:pass|passed|cleared).{0,45}(?:external|externals|exam|exams)", q))
    if internal_result_intent and external_result_intent:
        teacher_only = bool(
            re.search(r"\bteachers?\s+names?\b|\b(?:only|just)\b.{0,20}\bteachers?\b", q)
            or re.search(r"\bfacult(?:y|ies)\s+names?\b", q)
        )
        # If the user says “just want names” without naming teachers, the
        # natural subject is the students who match the predicates.
        student_name_only = not teacher_only and bool(
            re.search(r"\b(?:only|just)\b.{0,25}\bnames?\b", q)
            or re.search(r"\b(?:give|show|list|return)\b.{0,25}\bnames?\b", q)
        )
        if student_name_only:
            sql = (
                "SELECT DISTINCT s.full_name AS student_name "
                "FROM assessments a "
                "JOIN students s ON s.student_id = a.student_id "
                "WHERE a.internal_marks < 15 AND a.exam_marks >= 35 "
                "ORDER BY student_name"
            )
            interpretation = (
                "Return only distinct student names for students who failed internal "
                "assessment (<15/30) but passed external examination (>=35/70)."
            )
            expected_result = "Distinct student names matching the internal-fail/external-pass conditions."
            required_columns = ("students.full_name", "assessments.internal_marks", "assessments.exam_marks")
            execution_plan = (
                "Join assessments to students",
                "Apply internal fail threshold: internal_marks < 15 of 30",
                "Apply external pass threshold: exam_marks >= 35 of 70",
                "Return distinct student names only",
            )
        elif teacher_only:
            sql = (
                "SELECT DISTINCT c.faculty_name AS teacher "
                "FROM assessments a "
                "JOIN courses c ON c.course_id = a.course_id "
                "WHERE a.internal_marks < 15 AND a.exam_marks >= 35 "
                "ORDER BY teacher"
            )
            interpretation = (
                "Return only distinct teacher names for courses where students failed internal "
                "assessment (<15/30) but passed external examination (>=35/70)."
            )
            expected_result = "Distinct teacher names matching the internal-fail/external-pass conditions."
            required_columns = ("courses.faculty_name", "assessments.internal_marks", "assessments.exam_marks")
            execution_plan = (
                "Join assessments to courses",
                "Apply internal fail threshold: internal_marks < 15 of 30",
                "Apply external pass threshold: exam_marks >= 35 of 70",
                "Return distinct teacher names only",
            )
        else:
            sql = (
                "SELECT s.student_id, s.full_name, s.department, s.semester, "
                "c.course_id, c.course_name, c.faculty_name AS teacher, "
                "a.internal_marks, a.exam_marks AS external_marks, "
                "'Fail' AS internal_result, 'Pass' AS external_result "
                "FROM assessments a "
                "JOIN students s ON s.student_id = a.student_id "
                "JOIN courses c ON c.course_id = a.course_id "
                "WHERE a.internal_marks < 15 AND a.exam_marks >= 35 "
                "ORDER BY a.internal_marks ASC, a.exam_marks DESC, s.student_id"
            )
            interpretation = (
                "Find students who failed internal assessment (<15/30) but passed external "
                "examination (>=35/70), and show the course teacher."
            )
            expected_result = "Students, marks, and teachers matching the internal-fail/external-pass conditions."
            required_columns = (
                "students.student_id",
                "students.full_name",
                "courses.faculty_name",
                "assessments.internal_marks",
                "assessments.exam_marks",
            )
            execution_plan = (
                "Join assessment records to students and courses",
                "Apply internal fail threshold: internal_marks < 15 of 30",
                "Apply external pass threshold: exam_marks >= 35 of 70",
            )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=interpretation,
            required_tables=("students", "courses", "assessments"),
            required_columns=required_columns,
            requires_joins=True,
            requires_aggregation=False,
            execution_plan=execution_plan,
            sql_query=sql,
            expected_result=expected_result,
            recommended_chart="table",
        )

    # 2c. Component-level mark comparisons, for example “internal marks > 25
    # but external/exam marks < 25”. Keep this ahead of the generic performance
    # and faculty branches so the specific predicates are not lost.
    internal_condition = _extract_component_condition(
        raw, ("internal", "internals", "internal mark", "internal marks")
    )
    external_condition = _extract_component_condition(
        raw,
        ("external", "externals", "external mark", "external marks", "exam", "exams", "exam mark", "exam marks"),
    )
    if internal_condition and external_condition:
        internal_op, internal_value = internal_condition
        external_op, external_value = external_condition
        sql = (
            "SELECT s.student_id, s.full_name, s.department, s.semester, "
            "c.course_id, c.course_name, c.faculty_name AS teacher, "
            "a.internal_marks, a.exam_marks AS external_marks, a.assignment_score "
            "FROM assessments a "
            "JOIN students s ON s.student_id = a.student_id "
            "JOIN courses c ON c.course_id = a.course_id "
            f"WHERE a.internal_marks {internal_op} {internal_value:g} "
            f"AND a.exam_marks {external_op} {external_value:g} "
            "ORDER BY a.internal_marks DESC, a.exam_marks ASC, s.student_id"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=(
                f"Find students whose internal marks are {internal_op} {internal_value:g} "
                f"and external (exam) marks are {external_op} {external_value:g}; include the course teacher."
            ),
            required_tables=("students", "courses", "assessments"),
            required_columns=(
                "students.student_id",
                "students.full_name",
                "courses.faculty_name",
                "assessments.internal_marks",
                "assessments.exam_marks",
            ),
            requires_joins=True,
            requires_aggregation=False,
            execution_plan=(
                "Join assessment records to students and courses",
                f"Filter internal_marks {internal_op} {internal_value:g}",
                f"Filter exam_marks (external marks) {external_op} {external_value:g}",
            ),
            sql_query=sql,
            expected_result="Student assessment records matching both mark conditions, with course teacher names.",
            recommended_chart="table",
        )

    # 3. Faculty & courses queries
    if any(w in q for w in ("faculty", "professor", "teacher", "instructor", "handle", "teach")):
        where_parts = []
        if dept:
            where_parts.append(f"c.department = '{dept}'")
        where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
        sql = (
            "WITH enroll_cnt AS ("
            "  SELECT course_id, COUNT(DISTINCT student_id) AS enrolled_students "
            "  FROM enrollments GROUP BY course_id"
            "), course_perf AS ("
            "  SELECT course_id, ROUND(AVG(exam_marks), 2) AS avg_exam_marks "
            "  FROM assessments GROUP BY course_id"
            ") "
            "SELECT c.course_id, c.course_name, c.faculty_name, c.department, "
            "COALESCE(e.enrolled_students, 0) AS enrolled_students, cp.avg_exam_marks "
            "FROM courses c "
            "LEFT JOIN enroll_cnt e ON c.course_id = e.course_id "
            "LEFT JOIN course_perf cp ON c.course_id = cp.course_id "
            f"{where_sql} "
            "ORDER BY c.department, c.course_id"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=f"List faculty members and courses{' in ' + dept if dept else ' across all departments'} with enrollment counts.",
            required_tables=("courses", "enrollments", "assessments"),
            required_columns=("courses.course_id", "courses.course_name", "courses.faculty_name", "courses.department"),
            requires_joins=True,
            requires_aggregation=True,
            execution_plan=(
                "Pre-aggregate enrollment counts and average exam marks per course",
                "Join with courses table and filter by department if specified",
            ),
            sql_query=sql,
            expected_result="Course catalog with faculty names, department, enrollments, and average exam score.",
            recommended_chart="bar",
        )

    # 4. Attendance queries
    if "attendance" in q or "classes attended" in q:
        if any(w in q for w in ("department", "dept", "compare", "average by", "overview")):
            sql = (
                "SELECT s.department, COUNT(DISTINCT s.student_id) AS student_count, "
                "ROUND(100.0 * SUM(a.classes_attended) / NULLIF(SUM(a.total_classes), 0), 2) AS avg_attendance_pct, "
                "SUM(a.classes_attended) AS total_classes_attended, SUM(a.total_classes) AS total_classes_held "
                "FROM students s JOIN attendance a ON s.student_id = a.student_id "
                "GROUP BY s.department ORDER BY avg_attendance_pct DESC"
            )
            return FallbackQueryPlan(
                needs_clarification=False,
                clarification_question="",
                is_supported=True,
                unsupported_reason="",
                interpretation="Compare average student attendance percentage across departments.",
                required_tables=("students", "attendance"),
                required_columns=("students.department", "attendance.classes_attended", "attendance.total_classes"),
                requires_joins=True,
                requires_aggregation=True,
                execution_plan=(
                    "Join students and attendance on student_id",
                    "Aggregate attendance percentage per department",
                ),
                sql_query=sql,
                expected_result="Department-wise attendance percentage summary.",
                recommended_chart="bar",
            )

        thresh = _extract_threshold(question, 75.0)
        is_above = any(w in q for w in ("above", "over", "greater than", "more than", ">="))
        op = ">=" if is_above else "<"
        dept_filter = f"AND s.department = '{dept}'" if dept else ""
        sem_filter = f"AND s.semester = {sem}" if sem is not None else ""
        sql = (
            "WITH student_att AS ("
            "  SELECT student_id, SUM(classes_attended) AS classes_attended, SUM(total_classes) AS total_classes, "
            "  ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS attendance_pct "
            "  FROM attendance GROUP BY student_id"
            ") "
            "SELECT s.student_id, s.full_name, s.department, s.semester, "
            "sa.classes_attended, sa.total_classes, sa.attendance_pct "
            "FROM students s JOIN student_att sa ON s.student_id = sa.student_id "
            f"WHERE sa.attendance_pct {op} {thresh} {dept_filter} {sem_filter} "
            f"ORDER BY sa.attendance_pct {'DESC' if is_above else 'ASC'}, s.student_id"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=f"Find students whose overall attendance is {op} {thresh}%{' in ' + dept if dept else ''}.",
            required_tables=("students", "attendance"),
            required_columns=("students.student_id", "students.full_name", "students.department", "attendance.classes_attended", "attendance.total_classes"),
            requires_joins=True,
            requires_aggregation=True,
            execution_plan=(
                "Aggregate classes_attended and total_classes per student via CTE",
                f"Filter students with attendance_pct {op} {thresh}",
                "Sort results by attendance percentage",
            ),
            sql_query=sql,
            expected_result=f"Students with attendance {op} {thresh}%.",
            recommended_chart="bar",
        )

    # 5. Fee / balance / payment queries
    if any(w in q for w in ("fee", "fees", "balance", "pending", "outstanding", "paid", "payment", "due")):
        if any(w in q for w in ("department", "summary", "status", "total collection", "breakdown")) and "student" not in q and "which students" not in q:
            sql = (
                "SELECT s.department, fp.payment_status, COUNT(*) AS student_count, "
                "ROUND(SUM(fp.total_fees), 2) AS total_fees, "
                "ROUND(SUM(fp.amount_paid), 2) AS total_collected, "
                "ROUND(SUM(fp.total_fees - fp.amount_paid), 2) AS total_pending_balance "
                "FROM students s JOIN fee_payments fp ON s.student_id = fp.student_id "
                "GROUP BY s.department, fp.payment_status "
                "ORDER BY s.department, fp.payment_status"
            )
            return FallbackQueryPlan(
                needs_clarification=False,
                clarification_question="",
                is_supported=True,
                unsupported_reason="",
                interpretation="Summarize fee totals, collected amounts, and pending balances by department and payment status.",
                required_tables=("students", "fee_payments"),
                required_columns=("students.department", "fee_payments.total_fees", "fee_payments.amount_paid", "fee_payments.payment_status"),
                requires_joins=True,
                requires_aggregation=True,
                execution_plan=(
                    "Join students with fee_payments on student_id (1:1)",
                    "Aggregate total fees, paid amount, and pending balance by department and status",
                ),
                sql_query=sql,
                expected_result="Fee collection breakdown by department and payment status.",
                recommended_chart="bar",
            )

        filters = []
        if any(w in q for w in ("outstanding", "pending", "unpaid", "partial", "due", "owe")):
            if "total fees, amount paid" not in q and "all students" not in q:
                filters.append("(fp.total_fees - fp.amount_paid) > 0")
        elif "paid" in q and "amount paid" not in q:
            filters.append("fp.payment_status = 'Paid'")

        if dept:
            filters.append(f"s.department = '{dept}'")
        if sem is not None:
            filters.append(f"s.semester = {sem}")

        where_sql = f"WHERE {' AND '.join(filters)}" if filters else ""
        sql = (
            "SELECT s.student_id, s.full_name, s.department, s.semester, "
            "fp.total_fees, fp.amount_paid, (fp.total_fees - fp.amount_paid) AS pending_balance, "
            "fp.due_date, fp.payment_status "
            "FROM students s JOIN fee_payments fp ON s.student_id = fp.student_id "
            f"{where_sql} "
            "ORDER BY pending_balance DESC, s.student_id"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation="Retrieve student fee details including total fees, amount paid, and pending balance.",
            required_tables=("students", "fee_payments"),
            required_columns=("students.student_id", "students.full_name", "fee_payments.total_fees", "fee_payments.amount_paid", "fee_payments.payment_status"),
            requires_joins=True,
            requires_aggregation=False,
            execution_plan=(
                "Join students with fee_payments on student_id",
                "Compute pending_balance = total_fees - amount_paid",
                "Order by pending balance descending",
            ),
            sql_query=sql,
            expected_result="Student fee records with total, paid, and pending amounts.",
            recommended_chart="bar",
        )

    # 6. Course-level assessment performance
    if ("course" in q or "courses" in q or "subject" in q) and any(
        w in q for w in ("mark", "marks", "exam", "score", "performance", "average", "highest", "lowest", "top", "best")
    ):
        dept_filter = f"WHERE c.department = '{dept}'" if dept else ""
        order_dir = "ASC" if any(w in q for w in ("lowest", "worst", "bottom")) else "DESC"
        sql = (
            "SELECT c.course_id, c.course_name, c.department, c.faculty_name, "
            "COUNT(DISTINCT a.student_id) AS evaluated_students, "
            "ROUND(AVG(a.exam_marks), 2) AS avg_exam_marks, "
            "ROUND(AVG(a.internal_marks), 2) AS avg_internal_marks, "
            "ROUND(AVG(a.assignment_score), 2) AS avg_assignment_score, "
            "ROUND(AVG(a.internal_marks + a.exam_marks), 2) AS avg_total_marks "
            "FROM courses c JOIN assessments a ON c.course_id = a.course_id "
            f"{dept_filter} "
            "GROUP BY c.course_id, c.course_name, c.department, c.faculty_name "
            f"ORDER BY avg_exam_marks {order_dir}"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation="Compare average examination, internal, and assignment marks across courses.",
            required_tables=("courses", "assessments"),
            required_columns=("courses.course_name", "courses.department", "assessments.exam_marks", "assessments.internal_marks", "assessments.assignment_score"),
            requires_joins=True,
            requires_aggregation=True,
            execution_plan=(
                "Join courses with assessments on course_id",
                "Compute average exam, internal, assignment, and total marks per course",
                f"Order by avg_exam_marks {order_dir}",
            ),
            sql_query=sql,
            expected_result="Course-wise assessment averages ranked by exam marks.",
            recommended_chart="bar",
        )

    # 7. Department performance comparison / average exam marks per department
    if any(w in q for w in ("mark", "marks", "exam", "score", "performance", "assignment", "internal", "grade")):
        if any(w in q for w in ("top", "highest", "best")) and "student" in q:
            limit = _extract_limit(raw, 10)
            dept_filter = f"WHERE s.department = '{dept}'" if dept else ""
            sql = (
                "WITH student_perf AS ("
                "  SELECT student_id, ROUND(AVG(internal_marks), 2) AS avg_internal, "
                "  ROUND(AVG(exam_marks), 2) AS avg_exam, "
                "  ROUND(AVG(internal_marks + exam_marks), 2) AS avg_total_marks, "
                "  ROUND(AVG(assignment_score), 2) AS avg_assignment "
                "  FROM assessments GROUP BY student_id"
                ") "
                "SELECT s.student_id, s.full_name, s.department, s.semester, "
                "sp.avg_total_marks, sp.avg_exam, sp.avg_internal, sp.avg_assignment "
                "FROM students s JOIN student_perf sp ON s.student_id = sp.student_id "
                f"{dept_filter} "
                f"ORDER BY sp.avg_total_marks DESC LIMIT {limit}"
            )
            return FallbackQueryPlan(
                needs_clarification=False,
                clarification_question="",
                is_supported=True,
                unsupported_reason="",
                interpretation=f"Rank the top {limit} students by average total marks{' in ' + dept if dept else ''}.",
                required_tables=("students", "assessments"),
                required_columns=("students.student_id", "students.full_name", "assessments.internal_marks", "assessments.exam_marks"),
                requires_joins=True,
                requires_aggregation=True,
                execution_plan=(
                    "Aggregate assessment averages per student via CTE",
                    f"Join with students and return top {limit}",
                ),
                sql_query=sql,
                expected_result=f"Top {limit} performing students.",
                recommended_chart="bar",
            )

        sql = (
            "WITH student_att AS ("
            "  SELECT student_id, ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS attendance_pct "
            "  FROM attendance GROUP BY student_id"
            "), student_perf AS ("
            "  SELECT student_id, AVG(internal_marks) AS avg_internal, AVG(exam_marks) AS avg_exam, "
            "  AVG(assignment_score) AS avg_assignment, AVG(internal_marks + exam_marks) AS avg_total "
            "  FROM assessments GROUP BY student_id"
            ") "
            "SELECT s.department, COUNT(*) AS student_count, "
            "ROUND(AVG(sp.avg_exam), 2) AS avg_exam_marks, "
            "ROUND(AVG(sp.avg_internal), 2) AS avg_internal_marks, "
            "ROUND(AVG(sp.avg_assignment), 2) AS avg_assignment_score, "
            "ROUND(AVG(sp.avg_total), 2) AS avg_total_marks, "
            "ROUND(AVG(sa.attendance_pct), 2) AS avg_attendance_pct "
            "FROM students s "
            "JOIN student_perf sp ON s.student_id = sp.student_id "
            "JOIN student_att sa ON s.student_id = sa.student_id "
            "GROUP BY s.department ORDER BY avg_exam_marks DESC"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation="Compare academic examination marks, internal marks, assignment scores, and attendance across departments.",
            required_tables=("students", "assessments", "attendance"),
            required_columns=("students.department", "assessments.exam_marks", "assessments.internal_marks", "assessments.assignment_score"),
            requires_joins=True,
            requires_aggregation=True,
            execution_plan=(
                "Pre-aggregate per-student assessment and attendance metrics via CTEs",
                "Join with students and aggregate by department",
            ),
            sql_query=sql,
            expected_result="Department-wise academic performance comparison.",
            recommended_chart="bar",
        )

    # 8. Highest / most students department
    if ("highest" in q or "most" in q or "largest" in q or "max" in q) and "department" in q:
        sql = (
            "SELECT department, COUNT(*) AS student_count "
            "FROM students GROUP BY department ORDER BY student_count DESC"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation="Identify student counts per department ordered from highest to lowest.",
            required_tables=("students",),
            required_columns=("students.department", "students.student_id"),
            requires_joins=False,
            requires_aggregation=True,
            execution_plan=(
                "Group students by department",
                "Count students and sort descending to highlight highest department(s)",
            ),
            sql_query=sql,
            expected_result="Departments ranked by student headcount.",
            recommended_chart="bar",
        )

    # 9. Semester distribution
    if "semester" in q and ("count" in q or "how many" in q or "distribution" in q or "each" in q or "by" in q):
        dept_filter = f"WHERE department = '{dept}'" if dept else ""
        sql = (
            "SELECT semester, COUNT(*) AS student_count "
            f"FROM students {dept_filter} GROUP BY semester ORDER BY semester"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=f"Calculate student distribution across semesters{' for ' + dept if dept else ''}.",
            required_tables=("students",),
            required_columns=("students.semester", "students.student_id"),
            requires_joins=False,
            requires_aggregation=True,
            execution_plan=("Group students by semester", "Count students per semester"),
            sql_query=sql,
            expected_result="Student count per semester.",
            recommended_chart="bar",
        )

    # 10. Enrolled students by department (or list of students)
    if "department" in q or "enrolled" in q or "enrollment" in q or "how many students" in q:
        if "list" in q or ("show" in q and dept):
            where_parts = []
            if dept:
                where_parts.append(f"s.department = '{dept}'")
            if sem is not None:
                where_parts.append(f"s.semester = {sem}")
            where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
            sql = (
                "SELECT s.student_id, s.full_name, s.department, s.semester, s.email, s.admission_year "
                f"FROM students s {where_sql} ORDER BY s.student_id"
            )
            return FallbackQueryPlan(
                needs_clarification=False,
                clarification_question="",
                is_supported=True,
                unsupported_reason="",
                interpretation=f"Retrieve student records{' for ' + dept if dept else ''}.",
                required_tables=("students",),
                required_columns=("students.student_id", "students.full_name", "students.department", "students.semester"),
                requires_joins=False,
                requires_aggregation=False,
                execution_plan=("Filter students table by requested criteria", "Order by student_id"),
                sql_query=sql,
                expected_result="Matching student directory rows.",
                recommended_chart="table",
            )

        sql = (
            "WITH course_enrollments AS ("
            "  SELECT s.department, COUNT(DISTINCT s.student_id) AS unique_students, "
            "  COUNT(e.enrollment_id) AS course_enrollments "
            "  FROM students s LEFT JOIN enrollments e ON s.student_id = e.student_id "
            "  GROUP BY s.department"
            ") "
            "SELECT department, unique_students, course_enrollments "
            "FROM course_enrollments ORDER BY unique_students DESC"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation="Count enrolled students and total course enrollments for each department.",
            required_tables=("students", "enrollments"),
            required_columns=("students.department", "students.student_id", "enrollments.enrollment_id"),
            requires_joins=True,
            requires_aggregation=True,
            execution_plan=(
                "Join students with enrollments",
                "Count distinct students and total course enrollments per department",
            ),
            sql_query=sql,
            expected_result="Unique students and course enrollment totals per department.",
            recommended_chart="bar",
        )

    # 11. Courses catalog fallback
    if "course" in q or "courses" in q:
        where_sql = f"WHERE c.department = '{dept}'" if dept else ""
        sql = (
            "SELECT c.course_id, c.course_name, c.faculty_name, c.department, "
            "COUNT(DISTINCT e.student_id) AS enrolled_students "
            "FROM courses c LEFT JOIN enrollments e ON c.course_id = e.course_id "
            f"{where_sql} "
            "GROUP BY c.course_id, c.course_name, c.faculty_name, c.department "
            "ORDER BY c.course_id"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation="List courses, assigned faculty, department, and enrollment counts.",
            required_tables=("courses", "enrollments"),
            required_columns=("courses.course_id", "courses.course_name", "courses.faculty_name", "courses.department"),
            requires_joins=True,
            requires_aggregation=True,
            execution_plan=("Join courses and enrollments", "Count enrolled students per course"),
            sql_query=sql,
            expected_result="Course list with enrollment counts.",
            recommended_chart="bar",
        )

    # 12. Generic student listing fallback
    filters = []
    if dept:
        filters.append(f"department = '{dept}'")
    if sem is not None:
        filters.append(f"semester = {sem}")
    if filters:
        sql = (
            "SELECT student_id, full_name, department, semester, email, admission_year "
            f"FROM students WHERE {' AND '.join(filters)} ORDER BY student_id"
        )
        return FallbackQueryPlan(
            needs_clarification=False,
            clarification_question="",
            is_supported=True,
            unsupported_reason="",
            interpretation=f"Retrieve students matching filters ({', '.join(filters)}).",
            required_tables=("students",),
            required_columns=("students.student_id", "students.full_name", "students.department", "students.semester"),
            requires_joins=False,
            requires_aggregation=False,
            execution_plan=("Query students table with requested filters",),
            sql_query=sql,
            expected_result="Filtered student records.",
            recommended_chart="table",
        )

    return FallbackQueryPlan(
        needs_clarification=True,
        clarification_question=(
            "I could not map that phrasing unambiguously in local fallback mode. "
            "Try asking about department counts, attendance below 75%, outstanding fee balances, "
            "course exam averages, or faculty in a specific department (BCA, MCA, BSc Data Science)."
        ),
        is_supported=True,
        unsupported_reason="",
        interpretation="Ambiguous request in local schema-aware mode.",
        required_tables=(),
        required_columns=(),
        requires_joins=False,
        requires_aggregation=False,
        execution_plan=(),
        sql_query="",
        expected_result="",
        recommended_chart="table",
    )
