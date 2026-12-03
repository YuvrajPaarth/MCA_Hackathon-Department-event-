"""Security tests for AST SQL validator (read-only enforcement)."""

from __future__ import annotations

import pytest

from database import DatabaseError, execute_validated_sql
from sql_validator import validate_sql


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DELETE FROM students",
        "DELETE FROM students WHERE student_id = 'U0001'",
        "UPDATE students SET department = 'MCA' WHERE student_id = 'U0001'",
        "DROP TABLE students",
        "INSERT INTO students (student_id, full_name) VALUES ('U9999', 'Fake')",
        "ALTER TABLE students ADD COLUMN hacked TEXT",
        "CREATE TABLE evil (id INT)",
        "REPLACE INTO courses (course_id, course_name) VALUES ('C999', 'Evil')",
        "ATTACH DATABASE ':memory:' AS mem",
        "PRAGMA writable_schema = ON",
        "SELECT * FROM students; DROP TABLE courses;",
        "SELECT * FROM sqlite_master",
        "SELECT * FROM unknown_table",
        "WITH d AS (SELECT * FROM students) DELETE FROM students",
        "",
        "   ",
    ],
)
def test_dangerous_and_invalid_sql_rejected(malicious_sql: str) -> None:
    res = validate_sql(malicious_sql)
    assert not res.is_valid, f"Expected rejection for: {malicious_sql}"
    with pytest.raises(DatabaseError):
        execute_validated_sql(malicious_sql)


@pytest.mark.parametrize(
    "safe_sql",
    [
        "SELECT department, COUNT(*) AS cnt FROM students GROUP BY department",
        "WITH att AS (SELECT student_id, AVG(classes_attended) AS avg_att FROM attendance GROUP BY student_id) SELECT s.full_name, a.avg_att FROM students s JOIN att a ON s.student_id = a.student_id",
        "SELECT DISTINCT faculty_name FROM courses WHERE department = 'MCA';",
        "```sql\nSELECT course_id, course_name FROM courses ORDER BY course_id\n```",
    ],
)
def test_valid_readonly_select_accepted(safe_sql: str) -> None:
    res = validate_sql(safe_sql)
    assert res.is_valid, res.reason
    assert len(res.tables_accessed) >= 1
