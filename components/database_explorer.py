"""Read-only Database Explorer for inspecting all 6 university tables."""

from __future__ import annotations

import math
import pandas as pd
import streamlit as st

from database import DatabaseError, execute_internal_read
from services.schema_service import DatabaseSchemaSnapshot


def render_database_explorer(snapshot: DatabaseSchemaSnapshot | None) -> None:
    """Render interactive, strictly read-only table explorer with search, filters, and pagination."""
    st.markdown(
        """
        <div class="au-section-header">
            <h2>Database Explorer (Read-Only)</h2>
            <p>Inspect schemas, foreign keys, search records, and filter rows across all six SQLite tables. Write operations are disabled.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption("Data changes are made in the university SIS/ERP; this app reads approved exports only.")

    with st.expander("How teachers and staff update data", expanded=False):
        st.markdown(
            """
            This intelligence app deliberately never edits the live SQLite file. That keeps AI questions, charts,
            and dashboards safe and auditable. Data owners update the source system or an offline database copy,
            then publish a validated replacement for this app to read.

            **Safe refresh workflow**

            1. Update records in the university SIS/ERP or prepare a new SQLite export with the same six required tables.
            2. Validate the export offline and keep a backup of the current database file.
            3. Stop Streamlit, then either replace `university_intelligence.db` or point `.env` to the approved file with `DB_PATH=/absolute/path/to/new.db`.
            4. Restart Streamlit. Every KPI, chart, table, and AI answer will be recomputed from the refreshed file.

            There is intentionally no edit, delete, or SQL-write button here. For a campus deployment, the SIS/ERP
            remains the system of record and this app runs as the read-only intelligence layer over its approved exports.
            """
        )

    if snapshot is None or not snapshot.tables:
        st.error("Schema snapshot unavailable. Verify SQLite database connection.")
        return

    table_names = list(snapshot.tables.keys())
    selected_table = st.selectbox(
        "Select Database Table",
        options=table_names,
        format_func=lambda t: f"{t} ({snapshot.tables[t].row_count:,} records)",
    )
    table_meta = snapshot.tables[selected_table]

    # Schema & FK metadata panel
    with st.expander(f"Table Schema & Foreign Keys — `{selected_table}`", expanded=True):
        col_df = pd.DataFrame(
            [
                {
                    "Column": c.name,
                    "Type": c.data_type,
                    "Primary Key": "Yes" if c.is_pk else "No",
                    "Not Null": "Yes" if c.not_null else "No",
                }
                for c in table_meta.columns
            ]
        )
        sc1, sc2 = st.columns([2, 1])
        with sc1:
            st.dataframe(col_df, use_container_width=True, hide_index=True)
        with sc2:
            st.metric("Total Table Records", f"{table_meta.row_count:,}")
            if table_meta.foreign_keys:
                st.markdown("**Foreign Keys:**")
                for fk in table_meta.foreign_keys:
                    st.caption(f"`{fk.from_column}` → `{fk.to_table}.{fk.to_column}`")
            else:
                st.caption("Primary dimension table (no outgoing foreign keys).")

    # Safe parameterized query construction
    filter_col1, filter_col2, filter_col3 = st.columns([2, 1, 1])
    with filter_col1:
        search_text = st.text_input(
            "Search records",
            placeholder="Search by ID, name, email, course, faculty...",
            key=f"explorer_search_{selected_table}",
        ).strip()

    where_clauses: list[str] = []
    params: list[object] = []

    with filter_col2:
        if selected_table in {"students", "courses"}:
            dept_filter = st.selectbox(
                "Filter Department",
                options=["All", *snapshot.departments],
                key=f"explorer_dept_{selected_table}",
            )
            if dept_filter != "All":
                where_clauses.append("department = ?")
                params.append(dept_filter)
        elif selected_table == "fee_payments":
            status_filter = st.selectbox(
                "Filter Payment Status",
                options=["All", *snapshot.payment_statuses],
                key="explorer_fee_status",
            )
            if status_filter != "All":
                where_clauses.append("payment_status = ?")
                params.append(status_filter)
        elif selected_table in {"enrollments", "attendance", "assessments"}:
            course_filter = st.selectbox(
                "Filter Course ID",
                options=["All", *[c["course_id"] for c in snapshot.courses_catalog]],
                key=f"explorer_course_{selected_table}",
            )
            if course_filter != "All":
                where_clauses.append("course_id = ?")
                params.append(course_filter)
        else:
            st.write("")

    with filter_col3:
        if selected_table == "students":
            sem_filter = st.selectbox(
                "Filter Semester",
                options=["All", *[str(s) for s in snapshot.semesters]],
                key="explorer_sem",
            )
            if sem_filter != "All":
                where_clauses.append("semester = ?")
                params.append(int(sem_filter))
        else:
            page_size = st.selectbox("Rows per page", options=[25, 50, 100], index=0, key=f"ps_{selected_table}")

    if selected_table == "students":
        page_size = st.selectbox("Rows per page", options=[25, 50, 100], index=0, key="ps_students")

    if search_text:
        like_parts = [f'CAST("{c.name}" AS TEXT) LIKE ?' for c in table_meta.columns]
        where_clauses.append(f"({' OR '.join(like_parts)})")
        pattern = f"%{search_text}%"
        params.extend([pattern] * len(like_parts))

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    try:
        count_df = execute_internal_read(
            f'SELECT COUNT(*) AS total FROM "{selected_table}" {where_sql}',
            params=tuple(params),
        )
        total_matching = int(count_df.iloc[0]["total"])
    except DatabaseError as exc:
        st.error(f"Failed to query table `{selected_table}`: {exc}")
        return

    total_pages = max(1, math.ceil(total_matching / page_size))
    p_col1, p_col2, p_col3 = st.columns([1, 2, 1])
    with p_col1:
        st.metric("Matching Records", f"{total_matching:,}")
    with p_col2:
        current_page = st.number_input(
            f"Page (1 to {total_pages})",
            min_value=1,
            max_value=total_pages,
            value=1,
            step=1,
            key=f"page_{selected_table}_{total_matching}",
        )
    with p_col3:
        offset = (int(current_page) - 1) * int(page_size)
        st.caption(f"Showing rows {offset + 1 if total_matching else 0}–{min(offset + int(page_size), total_matching)} of {total_matching}")

    try:
        rows_df = execute_internal_read(
            f'SELECT * FROM "{selected_table}" {where_sql} LIMIT ? OFFSET ?',
            params=tuple([*params, int(page_size), int(offset)]),
        )
        if rows_df.empty:
            st.info("No records match your search or filter criteria.")
        else:
            st.dataframe(rows_df, use_container_width=True, hide_index=True)
    except DatabaseError as exc:
        st.error(f"Error loading table rows: {exc}")
