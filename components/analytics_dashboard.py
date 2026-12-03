"""Analytics and Insights dashboard powered by real multi-table SQL aggregations."""

from __future__ import annotations

import streamlit as st

from analytics import (
    get_admission_cohort_trends,
    get_course_performance_details,
    get_department_comparison,
    get_fee_by_department,
    get_student_level_insights,
)
from services.schema_service import DatabaseSchemaSnapshot
from visualizations import make_bar_chart, make_line_chart, make_scatter_chart


def render_analytics_dashboard(db_ok: bool, snapshot: DatabaseSchemaSnapshot | None) -> None:
    """Render deep department, course, attendance, fee, and student-level analytics."""
    st.markdown(
        """
        <div class="au-section-header">
            <h2>Analytics & Institutional Insights</h2>
            <p>Cross-dimensional SQLite analytics covering academic performance, attendance risk, fee collection, and student-level outcomes.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not db_ok:
        st.error("Database unavailable. Cannot compute analytics.")
        return

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        [
            "Department Comparisons",
            "Course Performance",
            "Attendance Analysis",
            "Fee Collection",
            "Student-Level Insights",
        ]
    )

    with tab1:
        dept_df = get_department_comparison()
        if dept_df.empty:
            st.info("No department comparison records found.")
        else:
            st.dataframe(dept_df, use_container_width=True, hide_index=True)
            c1, c2 = st.columns(2)
            with c1:
                fig1 = make_bar_chart(
                    dept_df,
                    x="department",
                    y="avg_total_marks",
                    title="Average Total Marks (Internal + Exam) by Department",
                    color="department",
                )
                st.plotly_chart(fig1, use_container_width=True)
            with c2:
                fig2 = make_bar_chart(
                    dept_df,
                    x="department",
                    y="avg_attendance_pct",
                    title="Average Attendance % by Department",
                    color="department",
                )
                st.plotly_chart(fig2, use_container_width=True)

            cohort_df = get_admission_cohort_trends()
            if not cohort_df.empty:
                fig3 = make_line_chart(
                    cohort_df,
                    x="admission_year",
                    y=["avg_attendance_pct", "avg_total_marks"],
                    title="Real Admission Cohort Overview (2023–2026)",
                )
                st.plotly_chart(fig3, use_container_width=True)

    with tab2:
        course_df = get_course_performance_details()
        if course_df.empty:
            st.info("No course performance records found.")
        else:
            st.dataframe(course_df, use_container_width=True, hide_index=True)
            c1, c2 = st.columns(2)
            with c1:
                fig = make_bar_chart(
                    course_df,
                    x="course_name",
                    y="avg_exam_marks",
                    title="Average Examination Marks by Course",
                    color="department",
                )
                st.plotly_chart(fig, use_container_width=True)
            with c2:
                fig2 = make_bar_chart(
                    course_df,
                    x="course_name",
                    y="avg_attendance_pct",
                    title="Average Attendance % by Course",
                    color="department",
                )
                st.plotly_chart(fig2, use_container_width=True)

    with tab3:
        students_df = get_student_level_insights()
        if students_df.empty:
            st.info("No attendance records available.")
        else:
            below_75 = students_df[students_df["attendance_pct"] < 75.0]
            below_60 = students_df[students_df["attendance_pct"] < 60.0]
            k1, k2, k3 = st.columns(3)
            k1.metric("Students ≥ 75% Attendance", f"{len(students_df) - len(below_75)}")
            k2.metric("Students < 75% Attendance", f"{len(below_75)}")
            k3.metric("Critical (< 60% Attendance)", f"{len(below_60)}")

            fig = make_scatter_chart(
                students_df,
                x="attendance_pct",
                y="avg_total_marks",
                title="Attendance % vs. Average Total Marks (All Students)",
                color="department",
                hover_name="full_name",
                height=400,
            )
            st.plotly_chart(fig, use_container_width=True)
            st.markdown("#### Students Below 75% Attendance")
            st.dataframe(
                below_75.sort_values("attendance_pct", ascending=True),
                use_container_width=True,
                hide_index=True,
            )

    with tab4:
        fee_dept_df = get_fee_by_department()
        if fee_dept_df.empty:
            st.info("No fee payment records found.")
        else:
            total_billed = fee_dept_df["total_fees"].sum()
            total_paid = fee_dept_df["amount_paid"].sum()
            total_pending = fee_dept_df["pending_balance"].sum()
            f1, f2, f3 = st.columns(3)
            f1.metric("Total Billed Fees", f"₹{total_billed:,.0f}")
            f2.metric("Total Collected", f"₹{total_paid:,.0f}")
            f3.metric("Total Pending Balance", f"₹{total_pending:,.0f}")

            c1, c2 = st.columns(2)
            with c1:
                fig1 = make_bar_chart(
                    fee_dept_df,
                    x="department",
                    y="amount_paid",
                    title="Collected Fees by Department & Payment Status",
                    color="payment_status",
                    barmode="stack",
                )
                st.plotly_chart(fig1, use_container_width=True)
            with c2:
                fig2 = make_bar_chart(
                    fee_dept_df,
                    x="department",
                    y="pending_balance",
                    title="Pending Fee Balance by Department",
                    color="payment_status",
                    barmode="group",
                )
                st.plotly_chart(fig2, use_container_width=True)

            st.dataframe(fee_dept_df, use_container_width=True, hide_index=True)

    with tab5:
        depts = ["All", *(snapshot.departments if snapshot else ())]
        dept_choice = st.selectbox("Filter Student Insights by Department", options=depts)
        s_df = get_student_level_insights(dept_choice)
        if s_df.empty:
            st.info("No student records found.")
        else:
            att_thresh = st.slider("Highlight Attendance Below (%)", 40, 95, 75)
            at_risk = s_df[(s_df["attendance_pct"] < att_thresh) & (s_df["avg_total_marks"] < 55.0)]
            st.caption(
                f"Showing **{len(s_df)}** students • **{len(at_risk)}** flagged with attendance < {att_thresh}% and total marks < 55."
            )
            st.dataframe(s_df, use_container_width=True, hide_index=True)
