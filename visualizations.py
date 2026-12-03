"""Plotly visualization builder with consistent Alliance dark-navy & gold styling."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

PALETTE = [
    "#42B8FF",  # Accent Blue
    "#D8B66A",  # Alliance Gold
    "#38D399",  # Emerald
    "#A78BFA",  # Violet
    "#F472B6",  # Rose
    "#FBBF24",  # Amber
]


def apply_alliance_theme(fig: go.Figure, title: str = "", height: int = 340) -> go.Figure:
    """Apply cohesive dark glassmorphism theme to any Plotly figure."""
    fig.update_layout(
        title=dict(
            text=title,
            font=dict(size=15, color="#F5F7FA", family="Inter, Segoe UI, sans-serif"),
            x=0.02,
            xanchor="left",
        )
        if title
        else None,
        paper_bgcolor="rgba(16, 28, 48, 0.0)",
        plot_bgcolor="rgba(16, 28, 48, 0.35)",
        font=dict(color="#E2E8F0", family="Inter, Segoe UI, sans-serif", size=12),
        colorway=PALETTE,
        height=height,
        margin=dict(l=24, r=20, t=48 if title else 24, b=28),
        legend=dict(
            bgcolor="rgba(8, 17, 31, 0.55)",
            bordercolor="rgba(216, 182, 106, 0.25)",
            borderwidth=1,
            font=dict(color="#E2E8F0", size=11),
        ),
        xaxis=dict(
            gridcolor="rgba(167, 180, 199, 0.12)",
            zerolinecolor="rgba(167, 180, 199, 0.18)",
            tickfont=dict(color="#CBD5E1"),
            title_font=dict(color="#A7B4C7"),
        ),
        yaxis=dict(
            gridcolor="rgba(167, 180, 199, 0.12)",
            zerolinecolor="rgba(167, 180, 199, 0.18)",
            tickfont=dict(color="#CBD5E1"),
            title_font=dict(color="#A7B4C7"),
        ),
    )
    return fig


def make_bar_chart(
    df: pd.DataFrame,
    x: str,
    y: str,
    title: str,
    color: str | None = None,
    barmode: str = "group",
    text_auto: bool = True,
    height: int = 340,
) -> go.Figure:
    fig = px.bar(
        df,
        x=x,
        y=y,
        color=color,
        barmode=barmode,
        text_auto=".2s" if text_auto else False,
        color_discrete_sequence=PALETTE,
    )
    fig.update_traces(
        marker_line_width=0,
        textposition="outside" if barmode == "group" else "inside",
        cliponaxis=False,
    )
    return apply_alliance_theme(fig, title=title, height=height)


def make_donut_chart(
    df: pd.DataFrame,
    names: str,
    values: str,
    title: str,
    height: int = 340,
) -> go.Figure:
    fig = px.pie(
        df,
        names=names,
        values=values,
        hole=0.55,
        color_discrete_sequence=PALETTE,
    )
    fig.update_traces(
        textposition="inside",
        textinfo="percent+label",
        marker=dict(line=dict(color="#08111F", width=2)),
    )
    return apply_alliance_theme(fig, title=title, height=height)


def make_line_chart(
    df: pd.DataFrame,
    x: str,
    y: list[str] | str,
    title: str,
    height: int = 340,
) -> go.Figure:
    fig = px.line(
        df,
        x=x,
        y=y,
        markers=True,
        color_discrete_sequence=PALETTE,
    )
    fig.update_traces(line=dict(width=3), marker=dict(size=8))
    return apply_alliance_theme(fig, title=title, height=height)


def make_scatter_chart(
    df: pd.DataFrame,
    x: str,
    y: str,
    title: str,
    color: str | None = None,
    hover_name: str | None = None,
    height: int = 360,
) -> go.Figure:
    fig = px.scatter(
        df,
        x=x,
        y=y,
        color=color,
        hover_name=hover_name,
        color_discrete_sequence=PALETTE,
        opacity=0.86,
    )
    fig.update_traces(marker=dict(size=9, line=dict(width=0.8, color="#08111F")))
    return apply_alliance_theme(fig, title=title, height=height)


def build_agent_chart(
    df: pd.DataFrame,
    preferred_type: str = "bar",
    title: str = "Query Results Visualization",
) -> tuple[go.Figure | None, str]:
    """Select and build an appropriate Plotly chart dynamically from retrieved DataFrame."""
    if df is None or df.empty or len(df) < 2 or len(df.columns) < 2:
        return None, "table"

    try:
        numeric_cols = [
            col
            for col in df.select_dtypes(include="number").columns
            if col.lower() not in {"enrollment_id", "payment_id", "assessment_id", "attendance_id"}
        ]
        categorical_cols = [col for col in df.columns if col not in numeric_cols]

        if not numeric_cols:
            return None, "table"

        # Scatter plot when requested or when comparing two continuous student metrics
        if preferred_type == "scatter" and len(numeric_cols) >= 2:
            non_id_num = [c for c in numeric_cols if c.lower() not in {"semester", "admission_year"}]
            if len(non_id_num) >= 2:
                color_col = "department" if "department" in df.columns else None
                hover_col = "full_name" if "full_name" in df.columns else (categorical_cols[0] if categorical_cols else None)
                fig = make_scatter_chart(
                    df.head(250),
                    x=non_id_num[0],
                    y=non_id_num[1],
                    title=title[:80],
                    color=color_col,
                    hover_name=hover_col,
                )
                return fig, "scatter"

        # Pie/donut chart for small categorical distributions
        if preferred_type == "pie" and categorical_cols and len(df) <= 10:
            fig = make_donut_chart(df, names=categorical_cols[0], values=numeric_cols[0], title=title[:80])
            return fig, "pie"

        # Line chart if admission_year / chronological x-axis
        if "admission_year" in df.columns and len(df) <= 20:
            y_cols = [c for c in numeric_cols if c != "admission_year"]
            if y_cols:
                fig = make_line_chart(df, x="admission_year", y=y_cols[0], title=title[:80])
                return fig, "line"

        # Default bar chart for categorical + numeric results
        if categorical_cols:
            label_col = (
                "full_name"
                if "full_name" in categorical_cols
                else ("course_name" if "course_name" in categorical_cols else categorical_cols[0])
            )
            value_cols = [c for c in numeric_cols if c.lower() not in {"semester", "admission_year"}]
            if not value_cols:
                value_cols = [numeric_cols[0]]

            plot_df = df.head(20)
            color_col = "department" if ("department" in df.columns and label_col != "department" and len(plot_df) > 3) else None
            fig = make_bar_chart(
                plot_df,
                x=label_col,
                y=value_cols[0],
                title=title[:80],
                color=color_col,
            )
            return fig, "bar"

        # Pure numeric dataframe -> histogram of first meaningful numeric column
        target_col = numeric_cols[0]
        fig = px.histogram(df.head(250), x=target_col, nbins=15, color_discrete_sequence=PALETTE)
        return apply_alliance_theme(fig, title=title[:80]), "histogram"

    except Exception:
        return None, "table"
