"""Main Streamlit entrypoint for Alliance University Intelligence (YANTRIX 2026)."""

from __future__ import annotations

import base64
import html
from pathlib import Path

import streamlit as st

# Streamlit requires page configuration before any imported module can emit UI
# elements (including secrets lookup errors). Keep this as the first command.
_APP_BASE_DIR = Path(__file__).resolve().parent
_APP_LOGO_PATH = _APP_BASE_DIR / "assets" / "alliance_logo.webp"
st.set_page_config(
    page_title="ALLIANCE UNIVERSITY INTELLIGENCE | YANTRIX 2026",
    page_icon=str(_APP_LOGO_PATH) if _APP_LOGO_PATH.exists() else None,
    layout="wide",
    initial_sidebar_state="collapsed",
)

from auth import current_user, init_auth_state, sign_out
from components.agent_monitor import render_agent_monitor
from components.analytics_dashboard import render_analytics_dashboard
from components.auth_page import render_auth_page
from components.chat_interface import render_chat_interface
from components.dashboard import render_dashboard
from components.database_explorer import render_database_explorer
from components.query_history import render_query_history
from components.sql_inspector import render_sql_inspector
from components.student_analysis import render_student_analysis
from config import CONFIG, logger
from database import DatabaseError, verify_database_file
from services.context_manager import ContextManager
from services.schema_service import inspect_database_schema
from theme import THEME_OPTIONS, current_theme, init_theme_state

NAV_SECTIONS = [
    "Dashboard",
    "Agent Activity",
    "Database Explorer",
    "SQL Inspector",
    "Analytics",
    "Student Analysis",
    "Query History",
]


@st.cache_data(show_spinner=False)
def _load_image_b64(path_str: str) -> str:
    path = Path(path_str)
    if not path.exists():
        return ""
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _inject_custom_css(campus_b64: str, theme: str = "Light glass") -> None:
    bg_layer = (
        f'background-image: linear-gradient(135deg, rgba(248, 251, 255, 0.88) 0%, rgba(233, 242, 250, 0.78) 50%, rgba(248, 251, 255, 0.91) 100%), '
        f'url("data:image/webp;base64,{campus_b64}"); '
        "background-size: cover; background-position: center; background-attachment: fixed;"
        if campus_b64
        else "background: radial-gradient(circle at top right, #F8FBFF, #EAF2F8 65%);"
    )

    theme_override = ""
    if theme == "Midnight glass":
        theme_override = """
        /* Midnight glass shell. The chatbot intentionally stays light for contrast. */
        .stApp {
            background: linear-gradient(135deg, #0D1B2A 0%, #152B43 55%, #0B1623 100%) !important;
            color: #E8F0F7 !important;
        }
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, rgba(9, 22, 37, 0.96), rgba(15, 35, 57, 0.94)) !important;
            border-right-color: rgba(146, 192, 221, 0.25) !important;
        }
        .au-hero, .au-kpi-card, .au-glass-panel, .au-trace-row {
            background: rgba(17, 34, 54, 0.82) !important;
            border-color: rgba(146, 192, 221, 0.24) !important;
            box-shadow: 0 14px 34px rgba(0, 0, 0, 0.28) !important;
        }
        .au-title, .au-section-header h2, .au-kpi-value, .au-trace-header {
            color: #F4F8FB !important;
        }
        .au-subtitle, .au-section-header p, .au-kpi-label, .au-kpi-sub,
        .au-trace-detail, .au-chat-meta {
            color: #B7C7D5 !important;
        }
        .au-chat-user {
            background: linear-gradient(135deg, #D9ECFA, #F0F7FC) !important;
            border-color: rgba(146, 192, 221, 0.52) !important;
            color: #1F3552 !important;
        }
        .au-chat-ai {
            background: rgba(255, 255, 255, 0.92) !important;
            border-color: rgba(42, 127, 184, 0.25) !important;
            color: #1F3552 !important;
        }
        .au-chat-ai *, .au-chat-user * {
            color: #1F3552 !important;
        }
        .au-status-pill, .au-user-strip {
            background: rgba(17, 34, 54, 0.74) !important;
            color: #E8F0F7 !important;
            border-color: rgba(146, 192, 221, 0.28) !important;
        }
        div[data-testid="stRadio"] label {
            background: rgba(17, 34, 54, 0.82) !important;
            border-color: rgba(146, 192, 221, 0.25) !important;
            color: #E8F0F7 !important;
        }
        div[data-testid="stRadio"] label p,
        div[data-testid="stRadio"] label span {
            color: #E8F0F7 !important;
        }
        div[data-testid="stRadio"] label:has(input:checked) {
            background: rgba(216, 182, 106, 0.2) !important;
            border-color: #D8B66A !important;
        }
        .stButton > button {
            background: rgba(17, 34, 54, 0.84) !important;
            color: #F4F8FB !important;
            border-color: rgba(146, 192, 221, 0.3) !important;
        }
        .stButton > button:hover {
            color: #D8B66A !important;
        }
        .stTextInput input, .stTextArea textarea, .stNumberInput input,
        div[data-baseweb="select"] > div {
            background: rgba(14, 29, 46, 0.9) !important;
            color: #F4F8FB !important;
            border-color: rgba(146, 192, 221, 0.3) !important;
        }
        .stTextInput label, .stTextArea label, .stNumberInput label,
        div[data-baseweb="select"] label {
            color: #D6E3ED !important;
        }
        div[data-baseweb="select"] *, div[data-testid="stSelectbox"] * {
            color: #F4F8FB !important;
        }
        div[data-testid="stMarkdownContainer"],
        div[data-testid="stMarkdownContainer"] p,
        div[data-testid="stMarkdownContainer"] li,
        div[data-testid="stMarkdownContainer"] strong,
        div[data-testid="stCaptionContainer"],
        div[data-testid="stWidgetLabel"] p {
            color: #E8F0F7 !important;
        }
        div[data-testid="stAlert"] {
            background: rgba(17, 34, 54, 0.88) !important;
            border-color: rgba(146, 192, 221, 0.3) !important;
            color: #F4F8FB !important;
        }
        div[data-testid="stAlert"] p, div[data-testid="stAlert"] span {
            color: #F4F8FB !important;
        }
        div[data-testid="stExpander"] details,
        div[data-testid="stExpander"] summary,
        div[data-testid="stExpander"] summary p,
        div[data-baseweb="tab"], div[data-baseweb="tab"] p {
            color: #E8F0F7 !important;
        }
        /* Keep the floating AI workspace light in both site themes. */
        div[data-testid="stPopoverBody"] {
            background: rgba(255, 255, 255, 0.97) !important;
            color: #1F3552 !important;
            border-color: rgba(68, 107, 139, 0.24) !important;
        }
        div[data-testid="stPopoverBody"] div[data-testid="stMarkdownContainer"],
        div[data-testid="stPopoverBody"] div[data-testid="stMarkdownContainer"] p,
        div[data-testid="stPopoverBody"] div[data-testid="stMarkdownContainer"] li,
        div[data-testid="stPopoverBody"] label,
        div[data-testid="stPopoverBody"] [data-testid="stCaptionContainer"],
        div[data-testid="stPopoverBody"] [data-testid="stWidgetLabel"] p {
            color: #1F3552 !important;
        }
        div[data-testid="stPopoverBody"] div[data-testid="stForm"] {
            background: rgba(239, 247, 253, 0.9) !important;
        }
        div[data-testid="stPopoverBody"] textarea,
        div[data-testid="stPopoverBody"] input {
            background: #FFFFFF !important;
            color: #1F3552 !important;
            border-color: rgba(68, 107, 139, 0.24) !important;
        }
        div[data-testid="stPopoverBody"] .stButton > button {
            background: rgba(255, 255, 255, 0.9) !important;
            color: #1F3552 !important;
        }
        div[data-testid="stPopoverBody"] .stButton > button[kind="primary"],
        div[data-testid="stPopoverBody"] .stButton > button[kind="primary"] * {
            background: linear-gradient(135deg, #2679AE, #42A5D9) !important;
            color: #FFFFFF !important;
        }
        """

    st.markdown(
        f"""
        <style>
        /* Hide unnecessary default Streamlit chrome while preserving sidebar toggle */
        #MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] {{
            visibility: hidden;
            height: 0;
        }}
        header[data-testid="stHeader"] {{
            background: transparent;
        }}

        /* Full-screen campus backdrop with controlled readability overlay */
        .stApp {{
            {bg_layer}
            color: #F5F7FA;
            font-family: 'Inter', 'Segoe UI', system-ui, -apple-system, sans-serif;
        }}

        .block-container {{
            padding-top: 1.4rem;
            padding-bottom: 2.5rem;
            max-width: 1380px;
        }}

        /* Sidebar glassmorphism */
        section[data-testid="stSidebar"] {{
            background: linear-gradient(180deg, rgba(8, 17, 31, 0.94) 0%, rgba(16, 28, 48, 0.92) 100%);
            border-right: 1px solid rgba(216, 182, 106, 0.25);
            backdrop-filter: blur(14px);
        }}

        /* Top Hero Banner */
        .au-hero {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 20px;
            padding: 18px 24px;
            margin-bottom: 20px;
            border-radius: 18px;
            background: linear-gradient(135deg, rgba(16, 28, 48, 0.88), rgba(10, 20, 36, 0.92));
            border: 1px solid rgba(216, 182, 106, 0.35);
            box-shadow: 0 14px 36px rgba(0, 0, 0, 0.38);
            backdrop-filter: blur(14px);
            animation: auFadeIn 0.4s ease-out;
        }}
        .au-hero-left {{
            display: flex;
            align-items: center;
            gap: 18px;
        }}
        .au-logo-frame {{
            width: 68px;
            height: 68px;
            border-radius: 50%;
            padding: 4px;
            background: rgba(255, 255, 255, 0.94);
            border: 2px solid #D8B66A;
            box-shadow: 0 0 20px rgba(216, 182, 106, 0.28);
            flex-shrink: 0;
        }}
        .au-logo-frame img {{
            width: 100%;
            height: 100%;
            object-fit: contain;
            border-radius: 50%;
        }}
        .au-title {{
            font-size: 1.55rem;
            font-weight: 800;
            letter-spacing: 0.04em;
            color: #F5F7FA;
            margin: 0;
            line-height: 1.2;
        }}
        .au-subtitle {{
            font-size: 0.92rem;
            color: #A7B4C7;
            margin-top: 3px;
        }}
        .au-tagline {{
            font-size: 0.8rem;
            color: #D8B66A;
            font-style: italic;
            letter-spacing: 0.03em;
            margin-top: 2px;
        }}
        .au-hero-right {{
            display: flex;
            flex-direction: column;
            align-items: flex-end;
            gap: 8px;
        }}
        .au-badge {{
            display: inline-block;
            padding: 5px 12px;
            border-radius: 999px;
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.06em;
            color: #08111F;
            background: linear-gradient(135deg, #E8CA82, #D8B66A);
        }}
        .au-status-row {{
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            justify-content: flex-end;
        }}
        .au-status-pill {{
            padding: 4px 10px;
            border-radius: 999px;
            font-size: 0.74rem;
            font-weight: 600;
            background: rgba(8, 17, 31, 0.75);
            border: 1px solid rgba(66, 184, 255, 0.45);
            color: #E2E8F0;
        }}

        /* Section headers */
        .au-section-header {{
            margin-bottom: 16px;
        }}
        .au-section-header h2 {{
            margin: 0;
            font-size: 1.35rem;
            font-weight: 700;
            color: #F5F7FA;
        }}
        .au-section-header p {{
            margin: 4px 0 0 0;
            font-size: 0.9rem;
            color: #A7B4C7;
        }}

        /* KPI Cards */
        .au-kpi-card {{
            background: rgba(18, 33, 54, 0.88);
            border: 1px solid rgba(167, 180, 199, 0.18);
            border-radius: 14px;
            padding: 18px 20px;
            box-shadow: 0 10px 26px rgba(0, 0, 0, 0.28);
            backdrop-filter: blur(10px);
            transition: transform 0.2s ease, border-color 0.2s ease;
        }}
        .au-kpi-card:hover {{
            transform: translateY(-2px);
            border-color: rgba(66, 184, 255, 0.5);
        }}
        .au-kpi-label {{
            font-size: 0.78rem;
            text-transform: uppercase;
            letter-spacing: 0.07em;
            color: #A7B4C7;
            font-weight: 600;
        }}
        .au-kpi-value {{
            font-size: 1.9rem;
            font-weight: 800;
            color: #F5F7FA;
            margin: 6px 0 4px 0;
        }}
        .au-kpi-sub {{
            font-size: 0.8rem;
            color: #94A3B8;
        }}

        /* Glass panels & trace rows */
        .au-glass-panel {{
            background: rgba(18, 33, 54, 0.86);
            border: 1px solid rgba(167, 180, 199, 0.2);
            border-radius: 14px;
            padding: 16px 18px;
            margin-bottom: 12px;
            backdrop-filter: blur(10px);
        }}
        .au-panel-title {{
            font-size: 0.9rem;
            font-weight: 700;
            color: #D8B66A;
            margin-bottom: 8px;
            text-transform: uppercase;
            letter-spacing: 0.05em;
        }}
        .au-trace-row {{
            background: rgba(16, 28, 48, 0.88);
            border: 1px solid rgba(167, 180, 199, 0.16);
            border-radius: 10px;
            padding: 12px 15px;
            margin-bottom: 9px;
        }}
        .au-trace-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 8px;
            color: #F5F7FA;
            font-size: 0.88rem;
        }}
        .au-trace-detail {{
            color: #CBD5E1;
            font-size: 0.84rem;
            margin-top: 6px;
        }}
        .au-pill {{
            padding: 2px 9px;
            border-radius: 999px;
            font-size: 0.72rem;
            font-weight: 700;
            border: 1px solid #42B8FF;
            background: rgba(8, 17, 31, 0.65);
        }}

        /* Chat bubbles */
        .au-chat-user {{
            background: linear-gradient(135deg, rgba(32, 66, 112, 0.88), rgba(20, 42, 74, 0.92));
            border: 1px solid rgba(66, 184, 255, 0.42);
            border-radius: 14px;
            padding: 13px 16px;
            margin: 10px 0 8px 0;
            color: #F5F7FA;
        }}
        .au-chat-ai {{
            background: rgba(18, 33, 54, 0.88);
            border: 1px solid rgba(216, 182, 106, 0.35);
            border-radius: 12px;
            padding: 10px 15px;
            margin-bottom: 8px;
        }}
        .au-chat-meta {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 0.78rem;
            color: #A7B4C7;
            margin-bottom: 4px;
        }}
        .au-divider {{
            border: none;
            border-top: 1px solid rgba(167, 180, 199, 0.16);
            margin: 18px 0;
        }}

        /* Inputs, buttons & tabs */
        .stButton > button {{
            border-radius: 10px;
            border: 1px solid rgba(66, 184, 255, 0.35);
            background: rgba(18, 33, 54, 0.88);
            color: #F5F7FA;
            font-weight: 600;
            transition: all 0.18s ease;
        }}
        .stButton > button:hover {{
            border-color: #D8B66A;
            color: #D8B66A;
        }}
        .stButton > button[kind="primary"] {{
            background: linear-gradient(135deg, #1E6FA8, #42B8FF);
            color: #08111F;
            border: none;
        }}

        @keyframes auFadeIn {{
            from {{ opacity: 0; transform: translateY(-6px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}

        @media (max-width: 768px) {{
            .block-container {{
                padding: 0.9rem 0.75rem 1.6rem;
            }}
            .au-hero {{ flex-direction: column; align-items: flex-start; }}
            .au-hero-right {{ align-items: flex-start; }}
            .au-status-row {{ justify-content: flex-start; }}
            .au-title {{ font-size: 1.18rem; letter-spacing: 0.02em; }}
            .au-logo-frame {{ width: 52px; height: 52px; }}
            .au-kpi-card {{ padding: 14px; }}
            .au-kpi-value {{ font-size: 1.5rem; }}
            [data-testid="stPlotlyChart"], [data-testid="stDataFrame"] {{ min-width: 0; }}
        }}

        /* Top navigation replaces the old sidebar selector. */
        div[data-testid="stRadio"] [role="radiogroup"] {{
            gap: 0.35rem;
            flex-wrap: wrap;
        }}
        div[data-testid="stRadio"] label {{
            border: 1px solid rgba(167, 180, 199, 0.2);
            border-radius: 999px;
            padding: 0.35rem 0.75rem;
            background: rgba(18, 33, 54, 0.75);
        }}
        div[data-testid="stRadio"] label:has(input:checked) {{
            border-color: #D8B66A;
            background: rgba(216, 182, 106, 0.16);
        }}

        /* Persistent floating AI entry point. */
        div[data-testid="stPopover"] {{
            position: fixed;
            right: 1.25rem;
            bottom: 1.25rem;
            z-index: 1000;
        }}
        div[data-testid="stPopover"] > button {{
            border-radius: 999px;
            padding: 0.7rem 1rem;
            background: linear-gradient(135deg, #1E6FA8, #42B8FF);
            color: #08111F;
            border: 2px solid rgba(216, 182, 106, 0.85);
            box-shadow: 0 10px 28px rgba(0, 0, 0, 0.4);
            font-weight: 800;
        }}
        div[data-testid="stPopoverBody"] {{
            width: min(540px, calc(100vw - 2rem));
            max-height: min(78vh, 760px);
            overflow-y: auto;
        }}
        .au-ai-panel-intro {{
            padding: 0.15rem 0 0.75rem;
        }}
        .au-ai-panel-title {{
            color: #F5F7FA;
            font-size: 1.2rem;
            font-weight: 800;
        }}
        .au-ai-panel-copy {{
            color: #A7B4C7;
            font-size: 0.82rem;
            line-height: 1.45;
            margin-top: 0.2rem;
        }}
        .au-ai-empty-state {{
            border: 1px solid rgba(66, 184, 255, 0.2);
            border-radius: 12px;
            background: rgba(18, 33, 54, 0.58);
            color: #A7B4C7;
            line-height: 1.45;
            margin: 0.35rem 0 0.9rem;
            padding: 0.7rem 0.8rem;
        }}
        .au-ai-empty-state strong {{
            color: #F5F7FA;
            display: block;
            margin-bottom: 0.2rem;
        }}

        /* Light translucent glass theme. */
        .stApp {{
            color: #1F3552;
        }}
        section[data-testid="stSidebar"] {{
            background: linear-gradient(180deg, rgba(255, 255, 255, 0.82), rgba(235, 244, 251, 0.74));
            border-right-color: rgba(39, 91, 132, 0.18);
            backdrop-filter: blur(18px);
        }}
        .au-hero {{
            background: linear-gradient(135deg, rgba(255, 255, 255, 0.76), rgba(241, 248, 253, 0.62));
            border-color: rgba(181, 133, 34, 0.35);
            box-shadow: 0 14px 36px rgba(54, 84, 111, 0.16);
        }}
        .au-title, .au-section-header h2, .au-kpi-value, .au-trace-header, .au-chat-user, .au-chat-ai {{
            color: #1F3552;
        }}
        .au-subtitle, .au-section-header p, .au-kpi-label, .au-chat-meta, .au-panel-copy, .au-trace-detail {{
            color: #5F7185;
        }}
        .au-tagline, .au-panel-title {{
            color: #8A671D;
        }}
        .au-status-pill {{
            background: rgba(255, 255, 255, 0.6);
            color: #31516D;
            border-color: rgba(42, 127, 184, 0.28);
        }}
        .au-kpi-card, .au-glass-panel, .au-chat-ai {{
            background: rgba(255, 255, 255, 0.68);
            border-color: rgba(68, 107, 139, 0.2);
            box-shadow: 0 10px 26px rgba(54, 84, 111, 0.12);
        }}
        .au-kpi-sub {{
            color: #718296;
        }}
        .au-trace-row {{
            background: rgba(247, 251, 254, 0.64);
            border-color: rgba(68, 107, 139, 0.16);
        }}
        .au-pill {{
            background: rgba(255, 255, 255, 0.7);
        }}
        .au-chat-user {{
            background: linear-gradient(135deg, rgba(218, 237, 252, 0.88), rgba(239, 247, 253, 0.82));
            border-color: rgba(42, 127, 184, 0.28);
        }}
        .au-divider {{
            border-top-color: rgba(68, 107, 139, 0.16);
        }}
        .stButton > button {{
            background: rgba(255, 255, 255, 0.72);
            color: #1F3552;
            border-color: rgba(42, 127, 184, 0.28);
        }}
        .stButton > button:hover {{
            border-color: #B58522;
            color: #7A5B18;
        }}
        .stButton > button[kind="primary"] {{
            background: linear-gradient(135deg, #2679AE, #42A5D9);
            color: #FFFFFF;
        }}
        div[data-testid="stRadio"] label {{
            background: rgba(255, 255, 255, 0.62);
            border-color: rgba(68, 107, 139, 0.2);
            color: #1F3552;
        }}
        div[data-testid="stRadio"] label p,
        div[data-testid="stRadio"] label span {{
            color: #1F3552 !important;
        }}
        div[data-testid="stRadio"] label:has(input:checked) {{
            background: rgba(181, 133, 34, 0.14);
            border-color: rgba(181, 133, 34, 0.62);
        }}
        div[data-testid="stPopover"] > button {{
            background: linear-gradient(135deg, #2679AE, #42A5D9);
            color: #FFFFFF;
            border-color: rgba(181, 133, 34, 0.7);
            box-shadow: 0 10px 28px rgba(54, 84, 111, 0.2);
        }}
        div[data-testid="stPopoverBody"] {{
            position: fixed !important;
            inset: auto !important;
            transform: none !important;
            width: min(470px, calc(100vw - 1rem)) !important;
            background: rgba(255, 255, 255, 0.9);
            border: 1px solid rgba(68, 107, 139, 0.2);
            box-shadow: 0 18px 42px rgba(54, 84, 111, 0.18);
            left: auto !important;
            right: 1rem !important;
            top: auto !important;
            bottom: 5.5rem !important;
            max-width: calc(100vw - 2rem) !important;
            z-index: 1001 !important;
        }}
        div[data-testid="stPopoverBody"] div[data-testid="stForm"] {{
            margin-top: 0.65rem;
            padding: 0.7rem 0.75rem 0.55rem;
            border: 1px solid rgba(42, 127, 184, 0.2);
            border-radius: 12px;
            background: rgba(239, 247, 253, 0.62);
        }}
        div[data-testid="stPopoverBody"] textarea {{
            min-height: 52px !important;
            max-height: 100px !important;
            resize: vertical;
        }}
        div[data-testid="stPopoverBody"] div[data-testid="stCaptionContainer"] {{
            margin-top: 0.25rem;
            font-size: 0.72rem;
        }}
        .au-ai-panel-title, .au-ai-empty-state strong {{
            color: #1F3552;
        }}
        .au-ai-panel-copy, .au-ai-empty-state {{
            color: #5F7185;
        }}
        .au-ai-empty-state {{
            background: rgba(239, 247, 253, 0.72);
            border-color: rgba(42, 127, 184, 0.2);
        }}
        .stTextInput input, .stTextArea textarea, .stNumberInput input,
        div[data-baseweb="select"] > div {{
            background: rgba(255, 255, 255, 0.78) !important;
            color: #1F3552 !important;
            border-color: rgba(68, 107, 139, 0.24) !important;
        }}
        .stTextInput label, .stTextArea label, .stNumberInput label,
        div[data-baseweb="select"] label {{
            color: #35536D !important;
        }}
        /* Streamlit-native controls must use the same readable light palette. */
        div[data-testid="stMarkdownContainer"],
        div[data-testid="stMarkdownContainer"] p,
        div[data-testid="stMarkdownContainer"] li,
        div[data-testid="stMarkdownContainer"] strong,
        div[data-testid="stCaptionContainer"],
        div[data-testid="stWidgetLabel"] p {{
            color: #1F3552 !important;
        }}
        div[data-testid="stAlert"] {{
            background: rgba(255, 255, 255, 0.82) !important;
            border: 1px solid rgba(42, 127, 184, 0.24) !important;
            color: #1F3552 !important;
        }}
        div[data-testid="stAlert"] p,
        div[data-testid="stAlert"] span {{
            color: #1F3552 !important;
        }}
        div[data-testid="stExpander"] details,
        div[data-testid="stExpander"] summary,
        div[data-testid="stExpander"] summary p {{
            color: #1F3552 !important;
        }}
        div[data-baseweb="tab"], div[data-baseweb="tab"] p {{
            color: #1F3552 !important;
        }}
        div[data-baseweb="select"] *,
        div[data-testid="stSelectbox"] *,
        div[data-testid="stMultiSelect"] * {{
            color: #1F3552 !important;
        }}
        .stButton > button *,
        .stDownloadButton > button * {{
            color: inherit !important;
        }}
        .stButton > button[kind="primary"],
        .stButton > button[kind="primary"] *,
        .stFormSubmitButton > button,
        .stFormSubmitButton > button * {{
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
        }}
        textarea::placeholder, input::placeholder {{
            color: #66798C !important;
            opacity: 1 !important;
        }}
        .au-auth-brand {{
            display: flex;
            align-items: center;
            gap: 18px;
            max-width: 940px;
            margin: 5vh auto 1.3rem;
            padding: 1.35rem 1.5rem;
            border: 1px solid rgba(181, 133, 34, 0.32);
            border-radius: 22px;
            background: rgba(255, 255, 255, 0.76);
            box-shadow: 0 18px 42px rgba(54, 84, 111, 0.14);
            backdrop-filter: blur(18px);
        }}
        .au-auth-logo {{
            width: 66px;
            height: 66px;
            padding: 4px;
            flex: 0 0 auto;
            border: 2px solid #B58522;
            border-radius: 50%;
            background: #FFFFFF;
        }}
        .au-auth-logo img {{
            width: 100%;
            height: 100%;
            object-fit: contain;
            border-radius: 50%;
        }}
        .au-auth-brand h1 {{
            margin: 0.15rem 0 0;
            color: #1F3552;
            font-size: clamp(1.35rem, 3vw, 2rem);
            letter-spacing: 0.025em;
        }}
        .au-auth-brand p {{
            margin: 0.35rem 0 0;
            color: #5F7185;
            line-height: 1.45;
        }}
        .au-auth-kicker {{
            color: #8A671D;
            font-size: 0.72rem;
            font-weight: 800;
            letter-spacing: 0.08em;
            text-transform: uppercase;
        }}
        .au-auth-intro, .au-auth-note {{
            max-width: 940px;
            margin-left: auto;
            margin-right: auto;
        }}
        .au-auth-intro {{
            margin-bottom: 0.75rem;
        }}
        .au-auth-intro h2 {{
            margin: 0;
            color: #1F3552;
            font-size: 1.45rem;
        }}
        .au-auth-intro p {{
            margin: 0.25rem 0 0;
            color: #5F7185;
        }}
        .au-auth-note {{
            display: flex;
            flex-direction: column;
            gap: 0.25rem;
            margin-top: 1rem;
            padding: 0.8rem 1rem;
            border-left: 3px solid #B58522;
            border-radius: 10px;
            background: rgba(255, 255, 255, 0.58);
            color: #5F7185;
            line-height: 1.45;
        }}
        .au-auth-note strong {{
            color: #1F3552;
        }}
        .au-user-strip {{
            display: inline-flex;
            align-items: center;
            gap: 0.35rem;
            margin: 0.05rem 0 0.6rem;
            padding: 0.45rem 0.75rem;
            border: 1px solid rgba(42, 127, 184, 0.2);
            border-radius: 999px;
            background: rgba(255, 255, 255, 0.56);
            color: #35536D;
            font-size: 0.82rem;
        }}
        .au-chat-mode {{
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 0.4rem;
            margin: 0.15rem 0 0.8rem;
            padding: 0.55rem 0.7rem;
            border: 1px solid rgba(42, 127, 184, 0.2);
            border-radius: 10px;
            background: rgba(239, 247, 253, 0.7);
            color: #5F7185;
            font-size: 0.78rem;
            line-height: 1.35;
        }}
        .au-chat-mode strong {{
            color: #1F3552;
        }}
        .au-chat-mode-dot {{
            width: 0.48rem;
            height: 0.48rem;
            border-radius: 50%;
            background: #2B9A6A;
            box-shadow: 0 0 0 3px rgba(43, 154, 106, 0.14);
        }}
        .au-chat-quick-label {{
            margin: 0.25rem 0 0.35rem;
            color: #5F7185;
            font-size: 0.76rem;
            font-weight: 800;
            letter-spacing: 0.04em;
            text-transform: uppercase;
        }}
        .au-chat-context {{
            margin: 0.35rem 0;
            padding: 0.55rem 0.7rem;
            border-left: 3px solid #B58522;
            border-radius: 8px;
            background: rgba(255, 248, 226, 0.72);
            color: #5F7185;
            font-size: 0.78rem;
            line-height: 1.4;
        }}
        .au-chat-context strong {{
            color: #7A5B18;
        }}
        @media (max-width: 768px) {{
            div[data-testid="stPopoverBody"] {{
                width: calc(100vw - 1rem) !important;
                right: 0.5rem !important;
                bottom: 5rem !important;
            }}
        }}
        .au-student-profile-head {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 1rem;
            margin: 0.7rem 0 0.9rem;
            padding: 0.85rem 1rem;
            border: 1px solid rgba(42, 127, 184, 0.22);
            border-radius: 14px;
            background: rgba(255, 255, 255, 0.7);
        }}
        .au-student-name {{
            color: #1F3552;
            font-size: 1.25rem;
            font-weight: 800;
        }}
        .au-student-meta {{
            color: #5F7185;
            font-size: 0.82rem;
            margin-top: 0.18rem;
        }}
        .au-student-risk {{
            padding: 0.28rem 0.65rem;
            border: 1px solid;
            border-radius: 999px;
            background: rgba(255, 255, 255, 0.62);
            font-size: 0.76rem;
            font-weight: 800;
            white-space: nowrap;
        }}
        {theme_override}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _init_session_state(db_ok: bool) -> None:
    if "context_manager" not in st.session_state:
        st.session_state.context_manager = ContextManager(max_turns=CONFIG.max_history_turns)
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    if "query_history" not in st.session_state:
        st.session_state.query_history = []
    if "nav_section" not in st.session_state or st.session_state.nav_section not in NAV_SECTIONS:
        st.session_state.nav_section = "Dashboard"
    if "schema_snapshot" not in st.session_state and db_ok:
        try:
            st.session_state.schema_snapshot = inspect_database_schema()
        except DatabaseError as exc:
            logger.error("Failed initial schema inspection: %s", exc)
            st.session_state.schema_snapshot = None


def main() -> None:
    campus_b64 = _load_image_b64(str(CONFIG.campus_image_path))
    logo_b64 = _load_image_b64(str(CONFIG.logo_image_path))
    init_theme_state()
    _inject_custom_css(campus_b64, current_theme())

    init_auth_state()
    if current_user() is None:
        render_auth_page(logo_b64)
        return

    db_ok, _db_status_msg = verify_database_file()
    _init_session_state(db_ok)
    snapshot = st.session_state.get("schema_snapshot")

    # Top Hero Header
    logo_html = (
        f'<div class="au-logo-frame"><img src="data:image/webp;base64,{logo_b64}" alt="Alliance University Emblem" /></div>'
        if logo_b64
        else ""
    )
    st.markdown(
        f"""
        <div class="au-hero">
            <div class="au-hero-left">
                {logo_html}
                <div>
                    <h1 class="au-title">{html.escape(CONFIG.app_title)}</h1>
                    <div class="au-subtitle">{html.escape(CONFIG.app_subtitle)}</div>
                    <div class="au-tagline">"{html.escape(CONFIG.tagline)}"</div>
                </div>
            </div>
            <div class="au-hero-right">
                <span class="au-badge">{html.escape(CONFIG.hackathon_badge)}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    signed_in_user = current_user()
    identity_col, theme_col, signout_col = st.columns([6, 2, 1])
    with identity_col:
        if signed_in_user:
            st.markdown(
                f'<div class="au-user-strip">Signed in as <strong>{html.escape(signed_in_user.full_name)}</strong> · {html.escape(signed_in_user.role)}</div>',
                unsafe_allow_html=True,
            )
    with theme_col:
        st.selectbox("Theme", options=THEME_OPTIONS, key="site_theme")
    with signout_col:
        if st.button("Sign out", key="sign_out_button", use_container_width=True):
            sign_out()
            st.rerun()

    # Navigation now lives at the top; the AI entry point remains available from
    # every page as a floating popover.
    nav_col, chatbot_col = st.columns([8, 1])
    with nav_col:
        selected_nav = st.radio(
            "Navigate",
            options=NAV_SECTIONS,
            index=NAV_SECTIONS.index(st.session_state.nav_section),
            horizontal=True,
            label_visibility="collapsed",
            key="top_navigation",
        )
        st.session_state.nav_section = selected_nav
    with chatbot_col:
        with st.popover("💬 Ask AI", use_container_width=True):
            render_chat_interface(db_ok, compact=True)

    # Route to selected workspace section
    if selected_nav == "Dashboard":
        render_dashboard(db_ok)
    elif selected_nav == "Agent Activity":
        render_agent_monitor()
    elif selected_nav == "Database Explorer":
        render_database_explorer(snapshot)
    elif selected_nav == "SQL Inspector":
        render_sql_inspector()
    elif selected_nav == "Analytics":
        render_analytics_dashboard(db_ok, snapshot)
    elif selected_nav == "Student Analysis":
        render_student_analysis(db_ok)
    elif selected_nav == "Query History":
        render_query_history()


if __name__ == "__main__":
    main()
