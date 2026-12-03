"""Tests for read-only database connectivity, schema discovery, joins, and analytics."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from analytics import (
    get_academic_performance_overview,
    get_attendance_overview,
    get_course_performance_details,
    get_dashboard_kpis,
    get_department_comparison,
    get_fee_by_department,
    get_student_course_analysis,
    get_student_directory,
    get_student_profile,
)
from config import CONFIG
from database import (
    DatabaseError,
    execute_internal_read,
    execute_validated_sql,
    get_readonly_connection,
    verify_database_file,
)
from services.schema_service import inspect_database_schema


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_database_exists_and_verifies() -> None:
    ok, msg = verify_database_file()
    assert ok, msg
    assert "6 tables verified" in msg


def test_all_six_tables_and_exact_counts() -> None:
    snapshot = inspect_database_schema()
    expected_counts = {
        "students": 250,
        "courses": 9,
        "enrollments": 750,
        "assessments": 750,
        "attendance": 750,
        "fee_payments": 250,
    }
    assert set(snapshot.tables.keys()) == set(expected_counts.keys())
    for tbl, count in expected_counts.items():
        assert snapshot.tables[tbl].row_count == count


def test_foreign_key_relationships_discovered() -> None:
    snapshot = inspect_database_schema()
    pairs = {(fk.from_table, fk.from_column, fk.to_table, fk.to_column) for fk in snapshot.relationships}
    expected = {
        ("enrollments", "student_id", "students", "student_id"),
        ("enrollments", "course_id", "courses", "course_id"),
        ("attendance", "student_id", "students", "student_id"),
        ("attendance", "course_id", "courses", "course_id"),
        ("assessments", "student_id", "students", "student_id"),
        ("assessments", "course_id", "courses", "course_id"),
        ("fee_payments", "student_id", "students", "student_id"),
    }
    assert expected.issubset(pairs)


def test_readonly_connection_blocks_writes() -> None:
    before_hash = _sha256(CONFIG.db_path)
    with get_readonly_connection() as conn:
        with pytest.raises((sqlite3.OperationalError, DatabaseError)):
            conn.execute("DELETE FROM students WHERE student_id = 'U0001'")
    after_hash = _sha256(CONFIG.db_path)
    assert before_hash == after_hash


def test_dashboard_kpis_and_fee_calculations() -> None:
    kpis = get_dashboard_kpis()
    assert kpis.error is None
    assert kpis.total_students == 250
    assert kpis.total_courses == 9
    assert kpis.total_enrollments == 750
    assert kpis.total_assessments == 750
    assert kpis.department_count == 3
    assert kpis.academic_years == ("2026-27",)
    assert kpis.avg_attendance_pct is not None and 0.0 < kpis.avg_attendance_pct < 100.0
    assert kpis.total_fees_billed is not None and kpis.total_fees_collected is not None
    assert kpis.outstanding_fee_balance == pytest.approx(
        kpis.total_fees_billed - kpis.total_fees_collected, abs=1e-2
    )


def test_multi_table_joins_without_inflation() -> None:
    dept_comp = get_department_comparison()
    assert not dept_comp.empty
    assert int(dept_comp["students"].sum()) == 250
    kpis = get_dashboard_kpis()
    assert float(dept_comp["total_fees"].sum()) == pytest.approx(kpis.total_fees_billed, abs=1.0)
    assert float(dept_comp["pending_balance"].sum()) == pytest.approx(kpis.outstanding_fee_balance, abs=1.0)


def test_internal_reads_are_also_select_only() -> None:
    before_hash = _sha256(CONFIG.db_path)
    with pytest.raises(DatabaseError, match="read-only validator"):
        execute_internal_read("DELETE FROM students WHERE student_id = 'U0001'")
    assert _sha256(CONFIG.db_path) == before_hash


def test_analytics_queries_execute_cleanly() -> None:
    assert not get_attendance_overview().empty
    assert not get_academic_performance_overview().empty
    assert len(get_course_performance_details()) == 9
    assert not get_fee_by_department().empty

    res = execute_validated_sql(
        """
        SELECT s.student_id, s.full_name, c.course_name
        FROM students s
        JOIN enrollments e ON s.student_id = e.student_id
        JOIN courses c ON e.course_id = c.course_id
        LIMIT 10
        """
    )
    assert res.row_count == 10
    assert set(res.tables_accessed) == {"students", "enrollments", "courses"}


def test_student_analysis_queries_return_profile_and_course_metrics() -> None:
    directory = get_student_directory("U0001")
    assert len(directory) == 1
    assert directory.iloc[0]["student_id"] == "U0001"

    profile = get_student_profile("U0001")
    assert len(profile) == 1
    assert 0.0 <= float(profile.iloc[0]["attendance_pct"]) <= 100.0
    assert float(profile.iloc[0]["pending_balance"]) >= 0.0

    courses = get_student_course_analysis("U0001")
    assert len(courses) > 0
    assert {"course_name", "attendance_pct", "total_marks"}.issubset(courses.columns)
