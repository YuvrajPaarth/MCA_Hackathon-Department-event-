"""Automatic SQLite schema, foreign-key, and domain metadata inspector."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from config import CONFIG
from database import get_readonly_connection


@dataclass(frozen=True)
class ColumnInfo:
    """Metadata for a single database column."""

    name: str
    data_type: str
    not_null: bool
    is_pk: bool


@dataclass(frozen=True)
class ForeignKeyInfo:
    """Foreign key relationship descriptor."""

    from_table: str
    from_column: str
    to_table: str
    to_column: str


@dataclass(frozen=True)
class TableSchema:
    """Complete metadata for a single SQLite table."""

    name: str
    row_count: int
    columns: tuple[ColumnInfo, ...]
    foreign_keys: tuple[ForeignKeyInfo, ...]


@dataclass(frozen=True)
class DatabaseSchemaSnapshot:
    """Full inspected schema snapshot used by Explorer and AI prompt builder."""

    tables: dict[str, TableSchema]
    relationships: tuple[ForeignKeyInfo, ...]
    departments: tuple[str, ...]
    semesters: tuple[int, ...]
    academic_years: tuple[str, ...]
    payment_statuses: tuple[str, ...]
    courses_catalog: tuple[dict[str, Any], ...]


def inspect_database_schema(db_path: Path | None = None) -> DatabaseSchemaSnapshot:
    """Automatically inspect tables, columns, row counts, FKs, and key domain values."""
    tables: dict[str, TableSchema] = {}
    relationships: list[ForeignKeyInfo] = []

    with get_readonly_connection(db_path=db_path) as conn:
        raw_tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY rowid"
            ).fetchall()
            if row[0] in CONFIG.allowed_tables
        ]

        for tbl in raw_tables:
            cnt = int(conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0])
            col_rows = conn.execute(f'PRAGMA table_info("{tbl}")').fetchall()
            cols = tuple(
                ColumnInfo(
                    name=str(r[1]),
                    data_type=str(r[2] or "TEXT"),
                    not_null=bool(r[3]),
                    is_pk=bool(r[5]),
                )
                for r in col_rows
            )

            fk_rows = conn.execute(f'PRAGMA foreign_key_list("{tbl}")').fetchall()
            tbl_fks: list[ForeignKeyInfo] = []
            for fk in fk_rows:
                info = ForeignKeyInfo(
                    from_table=tbl,
                    from_column=str(fk[3]),
                    to_table=str(fk[2]),
                    to_column=str(fk[4]),
                )
                tbl_fks.append(info)
                relationships.append(info)

            tables[tbl] = TableSchema(
                name=tbl,
                row_count=cnt,
                columns=cols,
                foreign_keys=tuple(tbl_fks),
            )

        departments = tuple(
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT department FROM students ORDER BY department"
            ).fetchall()
        )
        semesters = tuple(
            int(r[0])
            for r in conn.execute(
                "SELECT DISTINCT semester FROM students ORDER BY semester"
            ).fetchall()
        )
        academic_years = tuple(
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT academic_year FROM enrollments ORDER BY academic_year"
            ).fetchall()
        )
        payment_statuses = tuple(
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT payment_status FROM fee_payments ORDER BY payment_status"
            ).fetchall()
        )
        courses_catalog = tuple(
            dict(r)
            for r in conn.execute(
                "SELECT course_id, course_name, faculty_name, department FROM courses ORDER BY course_id"
            ).fetchall()
        )

    return DatabaseSchemaSnapshot(
        tables=tables,
        relationships=tuple(relationships),
        departments=departments,
        semesters=semesters,
        academic_years=academic_years,
        payment_statuses=payment_statuses,
        courses_catalog=courses_catalog,
    )


def format_schema_for_llm(snapshot: DatabaseSchemaSnapshot) -> str:
    """Render concise, accurate schema + join-safety guidelines for the AI agent."""
    lines = ["SQLITE DATABASE SCHEMA (READ-ONLY):"]
    for name, table in snapshot.tables.items():
        col_desc = ", ".join(
            f"{c.name} {c.data_type}{' PK' if c.is_pk else ''}" for c in table.columns
        )
        lines.append(f"- TABLE {name} ({table.row_count} rows): {col_desc}")

    lines.append("\nFOREIGN KEY RELATIONSHIPS:")
    for fk in snapshot.relationships:
        lines.append(
            f"- {fk.from_table}.{fk.from_column} -> {fk.to_table}.{fk.to_column}"
        )

    lines.append("\nDOMAIN VALUES & CRITICAL SQL RULES:")
    lines.append(f"- Departments: {', '.join(snapshot.departments)}")
    lines.append(f"- Semesters: {', '.join(str(s) for s in snapshot.semesters)}")
    lines.append(f"- Fee payment statuses: {', '.join(snapshot.payment_statuses)}")
    lines.append(
        "- Attendance percentage per record: ROUND(100.0 * classes_attended / NULLIF(total_classes, 0), 2). "
        "Student overall attendance percentage across courses: ROUND(100.0 * SUM(classes_attended) / NULLIF(SUM(total_classes), 0), 2)."
    )
    lines.append(
        "- Assessments scale: internal_marks (0-30), exam_marks (0-70), total_marks = internal_marks + exam_marks (0-100), assignment_score (0-100)."
    )
    lines.append(
        "- Fee balance per student: (total_fees - amount_paid) AS pending_balance. Each student has 1 row in fee_payments."
    )
    lines.append(
        "- IMPORTANT ANTI-INFLATION RULE: enrollments, attendance, and assessments each have 3 rows per student (one per course). "
        "NEVER join multiple one-to-many tables directly before aggregating! Use CTEs (WITH ... AS (...)) pre-aggregated by student_id or course_id, "
        "or match both student_id AND course_id when combining attendance and assessments."
    )
    return "\n".join(lines)
