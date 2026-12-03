"""Student-wise profile, course performance, attendance, and fee analysis."""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from analytics import get_student_course_analysis, get_student_directory, get_student_profile
from visualizations import make_bar_chart, make_donut_chart, make_scatter_chart


def _student_label(row: pd.Series) -> str:
    return f"{row['full_name']} · {row['student_id']} · {row['department']}"


def _risk_label(attendance_pct: float, avg_total_marks: float) -> tuple[str, str]:
    if attendance_pct < 60 or avg_total_marks < 45:
        return "Needs attention", "#C2413B"
    if attendance_pct < 75 or avg_total_marks < 55:
        return "Watch closely", "#A66B00"
    return "On track", "#2B7A55"


def render_student_analysis(db_ok: bool) -> None:
    """Render an individual student profile using only live read-only queries."""
    st.markdown(
        """
        <div class="au-section-header">
            <h2>Student Analysis</h2>
            <p>Open one student profile to understand attendance, course performance, assessment marks, and fee status.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not db_ok:
        st.error("Database unavailable. Cannot compute student analysis.")
        return

    search_text = st.text_input(
        "Find a student",
        placeholder="Search by name, student ID, department, or email…",
        key="student_analysis_search",
    )
    directory = get_student_directory(search_text)
    if directory.empty:
        st.info("No students match that search.")
        return

    selected_id = st.selectbox(
        "Select student",
        options=directory["student_id"].tolist(),
        format_func=lambda student_id: _student_label(
            directory.loc[directory["student_id"] == student_id].iloc[0]
        ),
        key="student_analysis_selected",
    )

    profile_df = get_student_profile(selected_id)
    course_df = get_student_course_analysis(selected_id)
    if profile_df.empty:
        st.error("Student profile could not be loaded.")
        return

    profile = profile_df.iloc[0]
    attendance_pct = float(profile["attendance_pct"])
    avg_total_marks = float(profile["avg_total_marks"])
    risk_label, risk_color = _risk_label(attendance_pct, avg_total_marks)

    st.markdown(
        f"""
        <div class="au-student-profile-head">
            <div>
                <div class="au-student-name">{html.escape(str(profile['full_name']))}</div>
                <div class="au-student-meta">{html.escape(str(profile['student_id']))} · {html.escape(str(profile['department']))} · Semester {int(profile['semester'])}</div>
            </div>
            <span class="au-student-risk" style="color: {risk_color}; border-color: {risk_color};">{risk_label}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Attendance", f"{attendance_pct:.2f}%")
    k2.metric("Average total marks", f"{avg_total_marks:.2f}/100")
    k3.metric("Courses analysed", f"{len(course_df)}")
    k4.metric("Pending fees", f"₹{float(profile['pending_balance']):,.0f}")

    overview_tab, courses_tab, fees_tab = st.tabs(["Overview", "Course details", "Fees"])

    with overview_tab:
        details_col, chart_col = st.columns([1, 2])
        with details_col:
            st.markdown("#### Student details")
            details_df = pd.DataFrame(
                {
                    "Field": ["Email", "Admission year", "Department", "Semester", "Classes attended"],
                    "Value": [
                        str(profile["email"]),
                        str(profile["admission_year"]),
                        str(profile["department"]),
                        str(profile["semester"]),
                        f"{int(profile['classes_attended'])} / {int(profile['total_classes'])}",
                    ],
                }
            )
            st.dataframe(details_df, use_container_width=True, hide_index=True)
        with chart_col:
            score_df = pd.DataFrame(
                {
                    "metric": ["Internal", "Exam", "Assignment", "Total"],
                    "score": [
                        float(profile["avg_internal_marks"]),
                        float(profile["avg_exam_marks"]),
                        float(profile["avg_assignment_score"]),
                        avg_total_marks,
                    ],
                }
            )
            st.plotly_chart(
                make_bar_chart(
                    score_df,
                    x="metric",
                    y="score",
                    title="Average assessment profile",
                    height=330,
                ),
                use_container_width=True,
            )

        if not course_df.empty:
            st.plotly_chart(
                make_scatter_chart(
                    course_df,
                    x="attendance_pct",
                    y="total_marks",
                    title="Attendance vs total marks by course",
                    hover_name="course_name",
                    height=360,
                ),
                use_container_width=True,
            )

    with courses_tab:
        if course_df.empty:
            st.info("No course-level enrollment, attendance, or assessment records were found.")
        else:
            st.plotly_chart(
                make_bar_chart(
                    course_df,
                    x="course_name",
                    y="total_marks",
                    title="Total marks by course",
                    height=350,
                ),
                use_container_width=True,
            )
            st.dataframe(course_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download student course analysis",
                data=course_df.to_csv(index=False).encode("utf-8"),
                file_name=f"student_{selected_id}_course_analysis.csv",
                mime="text/csv",
                key=f"student_course_download_{selected_id}",
            )

    with fees_tab:
        f1, f2, f3 = st.columns(3)
        f1.metric("Total fees", f"₹{float(profile['total_fees']):,.0f}")
        f2.metric("Amount paid", f"₹{float(profile['amount_paid']):,.0f}")
        f3.metric("Payment status", str(profile["payment_status"]))
        fee_df = pd.DataFrame(
            {
                "fee_status": ["Paid", "Pending"],
                "amount": [float(profile["amount_paid"]), float(profile["pending_balance"])],
            }
        )
        st.plotly_chart(
            make_donut_chart(
                fee_df,
                names="fee_status",
                values="amount",
                title="Fee payment split",
                height=330,
            ),
            use_container_width=True,
        )
