"""Main Dashboard component with real SQL KPI cards and Plotly visualizations."""

from __future__ import annotations

import streamlit as st

from analytics import (
    get_academic_performance_overview,
    get_attendance_overview,
    get_courses_by_department,
    get_dashboard_kpis,
    get_fee_payment_status,
    get_semester_distribution,
    get_students_by_department,
)
from visualizations import make_bar_chart, make_donut_chart


def _render_kpi_card(label: str, value_str: str, subtitle: str, accent: str = "#42B8FF") -> str:
    return f"""
    <div class="au-kpi-card" style="border-top: 3px solid {accent};">
        <div class="au-kpi-label">{label}</div>
        <div class="au-kpi-value">{value_str}</div>
        <div class="au-kpi-sub">{subtitle}</div>
    </div>
    """


def render_dashboard(db_ok: bool) -> None:
    """Render the welcome/main dashboard powered strictly by live SQLite queries."""
    st.markdown(
        """
        <div class="au-section-header">
            <h2>Executive University Intelligence Overview</h2>
            <p>Live institutional metrics computed directly from the read-only Alliance University SQLite database.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not db_ok:
        st.error("Database is currently disconnected. Unable to compute live KPIs or charts.")
        return

    kpis = get_dashboard_kpis()
    if kpis.error:
        st.error(f"Failed to load live dashboard KPIs: {kpis.error}")
        return

    c1, c2, c3 = st.columns(3)
    with c1:
        val = f"{kpis.total_students:,}" if kpis.total_students is not None else "Unavailable"
        dept_subtitle = (
            f"Registered across {kpis.department_count:,} department(s)"
            if kpis.department_count is not None
            else "Department count unavailable"
        )
        st.markdown(_render_kpi_card("Total Students", val, dept_subtitle, "#42B8FF"), unsafe_allow_html=True)
    with c2:
        val = f"{kpis.total_courses:,}" if kpis.total_courses is not None else "Unavailable"
        st.markdown(_render_kpi_card("Total Courses", val, "Active curriculum catalog", "#D8B66A"), unsafe_allow_html=True)
    with c3:
        val = f"{kpis.total_enrollments:,}" if kpis.total_enrollments is not None else "Unavailable"
        academic_year_subtitle = (
            f"Academic year(s): {', '.join(kpis.academic_years)}"
            if kpis.academic_years
            else "Academic year unavailable"
        )
        st.markdown(_render_kpi_card("Total Enrollments", val, academic_year_subtitle, "#38D399"), unsafe_allow_html=True)

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    c4, c5, c6 = st.columns(3)
    with c4:
        val = f"{kpis.total_assessments:,}" if kpis.total_assessments is not None else "Unavailable"
        st.markdown(_render_kpi_card("Total Assessments", val, "Internal, exam & assignment logs", "#A78BFA"), unsafe_allow_html=True)
    with c5:
        val = f"{kpis.avg_attendance_pct:.2f}%" if kpis.avg_attendance_pct is not None else "Unavailable"
        st.markdown(_render_kpi_card("Average Attendance", val, "Weighted across all class sessions", "#42B8FF"), unsafe_allow_html=True)
    with c6:
        if kpis.outstanding_fee_balance is not None:
            val = f"₹{kpis.outstanding_fee_balance:,.0f}"
            sub = (
                f"Collected ₹{kpis.total_fees_collected:,.0f} of ₹{kpis.total_fees_billed:,.0f}"
                if kpis.total_fees_collected is not None and kpis.total_fees_billed is not None
                else "Pending student fee receivables"
            )
        else:
            val = "Unavailable"
            sub = "Fee balance unavailable"
        st.markdown(_render_kpi_card("Outstanding Fee Balance", val, sub, "#D8B66A"), unsafe_allow_html=True)

    st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)

    # Row 1 Charts
    col_a, col_b = st.columns(2)
    with col_a:
        try:
            dept_df = get_students_by_department()
            if dept_df.empty:
                st.info("No department enrollment data available.")
            else:
                fig = make_bar_chart(
                    dept_df,
                    x="department",
                    y="student_count",
                    title="Students by Department",
                    color="department",
                )
                st.plotly_chart(fig, use_container_width=True)
        except Exception as exc:
            st.warning(f"Department chart unavailable: {exc}")

    with col_b:
        try:
            sem_df = get_semester_distribution()
            if sem_df.empty:
                st.info("No semester distribution data available.")
            else:
                fig = make_bar_chart(
                    sem_df,
                    x="semester_label",
                    y="student_count",
                    title="Student Semester Distribution",
                    color="department",
                    barmode="stack",
                )
                st.plotly_chart(fig, use_container_width=True)
        except Exception as exc:
            st.warning(f"Semester chart unavailable: {exc}")

    # Row 2 Charts
    col_c, col_d = st.columns(2)
    with col_c:
        try:
            course_df = get_courses_by_department()
            if course_df.empty:
                st.info("No course distribution data available.")
            else:
                fig = make_bar_chart(
                    course_df,
                    x="department",
                    y="course_count",
                    title="Course Distribution by Department",
                    color="department",
                )
                st.plotly_chart(fig, use_container_width=True)
        except Exception as exc:
            st.warning(f"Course chart unavailable: {exc}")

    with col_d:
        try:
            att_df = get_attendance_overview()
            if att_df.empty:
                st.info("No attendance data available.")
            else:
                fig = make_donut_chart(
                    att_df,
                    names="attendance_band",
                    values="student_count",
                    title="Attendance Overview (Student Standing)",
                )
                st.plotly_chart(fig, use_container_width=True)
        except Exception as exc:
            st.warning(f"Attendance chart unavailable: {exc}")

    # Row 3 Charts
    col_e, col_f = st.columns(2)
    with col_e:
        try:
            fee_df = get_fee_payment_status()
            if fee_df.empty:
                st.info("No fee payment data available.")
            else:
                fig = make_donut_chart(
                    fee_df,
                    names="payment_status",
                    values="student_count",
                    title="Fee Payment Status (Students)",
                )
                st.plotly_chart(fig, use_container_width=True)
        except Exception as exc:
            st.warning(f"Fee payment chart unavailable: {exc}")

    with col_f:
        try:
            perf_df = get_academic_performance_overview()
            if perf_df.empty:
                st.info("No assessment data available.")
            else:
                melted = perf_df.melt(
                    id_vars="department",
                    value_vars=["avg_internal_marks", "avg_exam_marks", "avg_assignment_score"],
                    var_name="metric",
                    value_name="average_score",
                )
                metric_labels = {
                    "avg_internal_marks": "Internal (0–30)",
                    "avg_exam_marks": "Exam (0–70)",
                    "avg_assignment_score": "Assignment (0–100)",
                }
                melted["metric"] = melted["metric"].map(metric_labels)
                fig = make_bar_chart(
                    melted,
                    x="department",
                    y="average_score",
                    title="Academic Performance Overview by Department",
                    color="metric",
                    barmode="group",
                )
                st.plotly_chart(fig, use_container_width=True)
        except Exception as exc:
            st.warning(f"Academic performance chart unavailable: {exc}")
