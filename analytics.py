"""Real SQL-backed analytics queries for Dashboard and Analytics sections."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from database import DatabaseError, execute_internal_read


@dataclass(frozen=True)
class DashboardKPIs:
    """Dynamically calculated KPI metrics from the SQLite database."""

    total_students: int | None
    total_courses: int | None
    total_enrollments: int | None
    total_assessments: int | None
    department_count: int | None
    academic_years: tuple[str, ...]
    avg_attendance_pct: float | None
    outstanding_fee_balance: float | None
    total_fees_billed: float | None
    total_fees_collected: float | None
    error: str | None = None


def get_dashboard_kpis() -> DashboardKPIs:
    """Compute all 6 core dashboard KPIs directly via SQLite queries."""
    try:
        counts_df = execute_internal_read(
            """
            SELECT
                (SELECT COUNT(*) FROM students) AS total_students,
                (SELECT COUNT(*) FROM courses) AS total_courses,
                (SELECT COUNT(*) FROM enrollments) AS total_enrollments,
                (SELECT COUNT(*) FROM assessments) AS total_assessments
                , (SELECT COUNT(DISTINCT department) FROM students) AS department_count
            """
        )
        academic_years_df = execute_internal_read(
            "SELECT DISTINCT academic_year FROM enrollments ORDER BY academic_year"
        )
        att_df = execute_internal_read(
            """
            SELECT ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS avg_att_pct
            FROM attendance
            """
        )
        fee_df = execute_internal_read(
            """
            SELECT
                ROUND(SUM(total_fees), 2) AS total_fees_billed,
                ROUND(SUM(amount_paid), 2) AS total_fees_collected,
                ROUND(SUM(total_fees - amount_paid), 2) AS outstanding_balance
            FROM fee_payments
            """
        )

        row_c = counts_df.iloc[0]
        row_a = att_df.iloc[0]
        row_f = fee_df.iloc[0]

        return DashboardKPIs(
            total_students=int(row_c["total_students"]),
            total_courses=int(row_c["total_courses"]),
            total_enrollments=int(row_c["total_enrollments"]),
            total_assessments=int(row_c["total_assessments"]),
            department_count=int(row_c["department_count"]),
            academic_years=tuple(str(year) for year in academic_years_df["academic_year"].tolist()),
            avg_attendance_pct=float(row_a["avg_att_pct"]) if pd.notna(row_a["avg_att_pct"]) else None,
            outstanding_fee_balance=float(row_f["outstanding_balance"]) if pd.notna(row_f["outstanding_balance"]) else None,
            total_fees_billed=float(row_f["total_fees_billed"]) if pd.notna(row_f["total_fees_billed"]) else None,
            total_fees_collected=float(row_f["total_fees_collected"]) if pd.notna(row_f["total_fees_collected"]) else None,
        )
    except (DatabaseError, Exception) as exc:
        return DashboardKPIs(
            total_students=None,
            total_courses=None,
            total_enrollments=None,
            total_assessments=None,
            department_count=None,
            academic_years=(),
            avg_attendance_pct=None,
            outstanding_fee_balance=None,
            total_fees_billed=None,
            total_fees_collected=None,
            error=str(exc),
        )


def get_students_by_department() -> pd.DataFrame:
    return execute_internal_read(
        """
        SELECT department, COUNT(*) AS student_count
        FROM students
        GROUP BY department
        ORDER BY student_count DESC, department
        """
    )


def get_semester_distribution() -> pd.DataFrame:
    return execute_internal_read(
        """
        SELECT 'Semester ' || semester AS semester_label, semester, department, COUNT(*) AS student_count
        FROM students
        GROUP BY semester, department
        ORDER BY semester, department
        """
    )


def get_courses_by_department() -> pd.DataFrame:
    return execute_internal_read(
        """
        SELECT
            c.department,
            COUNT(DISTINCT c.course_id) AS course_count,
            COUNT(DISTINCT e.student_id) AS enrolled_students
        FROM courses c
        LEFT JOIN enrollments e ON c.course_id = e.course_id
        GROUP BY c.department
        ORDER BY course_count DESC, c.department
        """
    )


def get_attendance_overview() -> pd.DataFrame:
    return execute_internal_read(
        """
        WITH student_att AS (
            SELECT
                student_id,
                ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS attendance_pct
            FROM attendance
            GROUP BY student_id
        )
        SELECT
            CASE
                WHEN attendance_pct >= 75.0 THEN '75% and Above (Safe)'
                WHEN attendance_pct >= 60.0 THEN '60% - 74.9% (Watch)'
                ELSE 'Below 60% (Critical)'
            END AS attendance_band,
            COUNT(*) AS student_count,
            ROUND(AVG(attendance_pct), 2) AS avg_pct
        FROM student_att
        GROUP BY attendance_band
        ORDER BY avg_pct DESC
        """
    )


def get_fee_payment_status() -> pd.DataFrame:
    return execute_internal_read(
        """
        SELECT
            payment_status,
            COUNT(*) AS student_count,
            ROUND(SUM(total_fees), 2) AS total_fees,
            ROUND(SUM(amount_paid), 2) AS amount_paid,
            ROUND(SUM(total_fees - amount_paid), 2) AS pending_balance
        FROM fee_payments
        GROUP BY payment_status
        ORDER BY student_count DESC
        """
    )


def get_academic_performance_overview() -> pd.DataFrame:
    return execute_internal_read(
        """
        WITH student_perf AS (
            SELECT
                student_id,
                AVG(internal_marks) AS avg_internal,
                AVG(exam_marks) AS avg_exam,
                AVG(assignment_score) AS avg_assignment,
                AVG(internal_marks + exam_marks) AS avg_total
            FROM assessments
            GROUP BY student_id
        )
        SELECT
            s.department,
            ROUND(AVG(sp.avg_internal), 2) AS avg_internal_marks,
            ROUND(AVG(sp.avg_exam), 2) AS avg_exam_marks,
            ROUND(AVG(sp.avg_assignment), 2) AS avg_assignment_score,
            ROUND(AVG(sp.avg_total), 2) AS avg_total_marks
        FROM students s
        JOIN student_perf sp ON s.student_id = sp.student_id
        GROUP BY s.department
        ORDER BY avg_total_marks DESC
        """
    )


def get_department_comparison() -> pd.DataFrame:
    """Full department comparison across enrollment, attendance, marks, and fees without join inflation."""
    return execute_internal_read(
        """
        WITH att AS (
            SELECT
                student_id,
                ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS att_pct
            FROM attendance
            GROUP BY student_id
        ),
        perf AS (
            SELECT
                student_id,
                AVG(internal_marks) AS avg_internal,
                AVG(exam_marks) AS avg_exam,
                AVG(assignment_score) AS avg_assignment,
                AVG(internal_marks + exam_marks) AS avg_total
            FROM assessments
            GROUP BY student_id
        )
        SELECT
            s.department,
            COUNT(s.student_id) AS students,
            ROUND(AVG(a.att_pct), 2) AS avg_attendance_pct,
            ROUND(AVG(p.avg_internal), 2) AS avg_internal_marks,
            ROUND(AVG(p.avg_exam), 2) AS avg_exam_marks,
            ROUND(AVG(p.avg_assignment), 2) AS avg_assignment_score,
            ROUND(AVG(p.avg_total), 2) AS avg_total_marks,
            ROUND(SUM(fp.total_fees), 2) AS total_fees,
            ROUND(SUM(fp.amount_paid), 2) AS collected_fees,
            ROUND(SUM(fp.total_fees - fp.amount_paid), 2) AS pending_balance
        FROM students s
        LEFT JOIN att a ON s.student_id = a.student_id
        LEFT JOIN perf p ON s.student_id = p.student_id
        LEFT JOIN fee_payments fp ON s.student_id = fp.student_id
        GROUP BY s.department
        ORDER BY avg_total_marks DESC
        """
    )


def get_course_performance_details() -> pd.DataFrame:
    return execute_internal_read(
        """
        WITH enroll_counts AS (
            SELECT course_id, COUNT(DISTINCT student_id) AS enrolled_students
            FROM enrollments
            GROUP BY course_id
        ),
        att_course AS (
            SELECT
                course_id,
                ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS avg_attendance_pct
            FROM attendance
            GROUP BY course_id
        ),
        assess_course AS (
            SELECT
                course_id,
                ROUND(AVG(internal_marks), 2) AS avg_internal_marks,
                ROUND(AVG(exam_marks), 2) AS avg_exam_marks,
                ROUND(AVG(assignment_score), 2) AS avg_assignment_score,
                ROUND(AVG(internal_marks + exam_marks), 2) AS avg_total_marks
            FROM assessments
            GROUP BY course_id
        )
        SELECT
            c.course_id,
            c.course_name,
            c.department,
            c.faculty_name,
            COALESCE(e.enrolled_students, 0) AS enrolled_students,
            at_c.avg_attendance_pct,
            as_c.avg_internal_marks,
            as_c.avg_exam_marks,
            as_c.avg_assignment_score,
            as_c.avg_total_marks
        FROM courses c
        LEFT JOIN enroll_counts e ON c.course_id = e.course_id
        LEFT JOIN att_course at_c ON c.course_id = at_c.course_id
        LEFT JOIN assess_course as_c ON c.course_id = as_c.course_id
        ORDER BY as_c.avg_exam_marks DESC
        """
    )


def get_fee_by_department() -> pd.DataFrame:
    return execute_internal_read(
        """
        SELECT
            s.department,
            fp.payment_status,
            COUNT(*) AS student_count,
            ROUND(SUM(fp.total_fees), 2) AS total_fees,
            ROUND(SUM(fp.amount_paid), 2) AS amount_paid,
            ROUND(SUM(fp.total_fees - fp.amount_paid), 2) AS pending_balance
        FROM students s
        JOIN fee_payments fp ON s.student_id = fp.student_id
        GROUP BY s.department, fp.payment_status
        ORDER BY s.department, fp.payment_status
        """
    )


def get_student_level_insights(department: str | None = None) -> pd.DataFrame:
    dept_filter = "WHERE s.department = ?" if department and department != "All" else ""
    params: tuple[Any, ...] = (department,) if department and department != "All" else ()
    return execute_internal_read(
        f"""
        WITH att AS (
            SELECT
                student_id,
                ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS attendance_pct
            FROM attendance
            GROUP BY student_id
        ),
        perf AS (
            SELECT
                student_id,
                ROUND(AVG(internal_marks), 2) AS avg_internal_marks,
                ROUND(AVG(exam_marks), 2) AS avg_exam_marks,
                ROUND(AVG(assignment_score), 2) AS avg_assignment_score,
                ROUND(AVG(internal_marks + exam_marks), 2) AS avg_total_marks
            FROM assessments
            GROUP BY student_id
        )
        SELECT
            s.student_id,
            s.full_name,
            s.department,
            s.semester,
            s.admission_year,
            a.attendance_pct,
            p.avg_internal_marks,
            p.avg_exam_marks,
            p.avg_assignment_score,
            p.avg_total_marks,
            fp.total_fees,
            fp.amount_paid,
            (fp.total_fees - fp.amount_paid) AS pending_balance,
            fp.payment_status
        FROM students s
        LEFT JOIN att a ON s.student_id = a.student_id
        LEFT JOIN perf p ON s.student_id = p.student_id
        LEFT JOIN fee_payments fp ON s.student_id = fp.student_id
        {dept_filter}
        ORDER BY p.avg_total_marks DESC, a.attendance_pct DESC
        """,
        params=params,
    )


def get_student_directory(search_text: str = "") -> pd.DataFrame:
    """Return the searchable student directory used by Student Analysis."""
    search = search_text.strip()
    clauses = ["1 = 1"]
    params: tuple[Any, ...] = ()
    if search:
        pattern = f"%{search}%"
        clauses.append("(student_id LIKE ? OR full_name LIKE ? OR department LIKE ? OR email LIKE ?)")
        params = (pattern, pattern, pattern, pattern)
    return execute_internal_read(
        f"""
        SELECT student_id, full_name, department, semester, email, admission_year
        FROM students
        WHERE {' AND '.join(clauses)}
        ORDER BY full_name, student_id
        """,
        params=params,
    )


def get_student_profile(student_id: str) -> pd.DataFrame:
    """Return one read-only, pre-aggregated profile row for a student."""
    return execute_internal_read(
        """
        WITH att AS (
            SELECT
                student_id,
                ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2) AS attendance_pct,
                SUM(classes_attended) AS classes_attended,
                SUM(total_classes) AS total_classes
            FROM attendance
            WHERE student_id = ?
            GROUP BY student_id
        ),
        perf AS (
            SELECT
                student_id,
                ROUND(AVG(internal_marks), 2) AS avg_internal_marks,
                ROUND(AVG(exam_marks), 2) AS avg_exam_marks,
                ROUND(AVG(assignment_score), 2) AS avg_assignment_score,
                ROUND(AVG(internal_marks + exam_marks), 2) AS avg_total_marks,
                COUNT(*) AS assessed_courses
            FROM assessments
            WHERE student_id = ?
            GROUP BY student_id
        ),
        fees AS (
            SELECT
                student_id,
                ROUND(SUM(total_fees), 2) AS total_fees,
                ROUND(SUM(amount_paid), 2) AS amount_paid,
                ROUND(SUM(total_fees - amount_paid), 2) AS pending_balance,
                MAX(payment_status) AS payment_status
            FROM fee_payments
            WHERE student_id = ?
            GROUP BY student_id
        )
        SELECT
            s.student_id,
            s.full_name,
            s.department,
            s.semester,
            s.email,
            s.admission_year,
            COALESCE(a.attendance_pct, 0) AS attendance_pct,
            COALESCE(a.classes_attended, 0) AS classes_attended,
            COALESCE(a.total_classes, 0) AS total_classes,
            COALESCE(p.avg_internal_marks, 0) AS avg_internal_marks,
            COALESCE(p.avg_exam_marks, 0) AS avg_exam_marks,
            COALESCE(p.avg_assignment_score, 0) AS avg_assignment_score,
            COALESCE(p.avg_total_marks, 0) AS avg_total_marks,
            COALESCE(p.assessed_courses, 0) AS assessed_courses,
            COALESCE(f.total_fees, 0) AS total_fees,
            COALESCE(f.amount_paid, 0) AS amount_paid,
            COALESCE(f.pending_balance, 0) AS pending_balance,
            COALESCE(f.payment_status, 'Unknown') AS payment_status
        FROM students s
        LEFT JOIN att a ON s.student_id = a.student_id
        LEFT JOIN perf p ON s.student_id = p.student_id
        LEFT JOIN fees f ON s.student_id = f.student_id
        WHERE s.student_id = ?
        """,
        params=(student_id, student_id, student_id, student_id),
    )


def get_student_course_analysis(student_id: str) -> pd.DataFrame:
    """Return course-level attendance and performance for one student."""
    return execute_internal_read(
        """
        SELECT
            c.course_id,
            c.course_name,
            c.faculty_name,
            c.department,
            e.academic_year,
            ROUND(100.0 * COALESCE(a.classes_attended, 0) / NULLIF(a.total_classes, 0), 2) AS attendance_pct,
            ROUND(COALESCE(p.internal_marks, 0), 2) AS internal_marks,
            ROUND(COALESCE(p.exam_marks, 0), 2) AS exam_marks,
            ROUND(COALESCE(p.assignment_score, 0), 2) AS assignment_score,
            ROUND(COALESCE(p.internal_marks, 0) + COALESCE(p.exam_marks, 0), 2) AS total_marks
        FROM enrollments e
        JOIN courses c ON c.course_id = e.course_id
        LEFT JOIN (
            SELECT student_id, course_id, SUM(classes_attended) AS classes_attended, SUM(total_classes) AS total_classes
            FROM attendance
            GROUP BY student_id, course_id
        ) a ON a.student_id = e.student_id AND a.course_id = e.course_id
        LEFT JOIN (
            SELECT student_id, course_id, AVG(internal_marks) AS internal_marks, AVG(exam_marks) AS exam_marks, AVG(assignment_score) AS assignment_score
            FROM assessments
            GROUP BY student_id, course_id
        ) p ON p.student_id = e.student_id AND p.course_id = e.course_id
        WHERE e.student_id = ?
        ORDER BY c.course_name, e.academic_year
        """,
        params=(student_id,),
    )


def get_admission_cohort_trends() -> pd.DataFrame:
    """Real chronological cohort summary by admission_year."""
    return execute_internal_read(
        """
        WITH perf AS (
            SELECT student_id, AVG(internal_marks + exam_marks) AS avg_total
            FROM assessments
            GROUP BY student_id
        ),
        att AS (
            SELECT student_id, 100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0) AS att_pct
            FROM attendance
            GROUP BY student_id
        )
        SELECT
            s.admission_year,
            COUNT(*) AS student_count,
            ROUND(AVG(a.att_pct), 2) AS avg_attendance_pct,
            ROUND(AVG(p.avg_total), 2) AS avg_total_marks
        FROM students s
        LEFT JOIN att a ON s.student_id = a.student_id
        LEFT JOIN perf p ON s.student_id = p.student_id
        GROUP BY s.admission_year
        ORDER BY s.admission_year
        """
    )
