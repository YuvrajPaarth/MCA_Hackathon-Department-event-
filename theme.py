"""Theme choices shared by the app shell and authentication screen."""

from __future__ import annotations

import streamlit as st

THEME_OPTIONS = ("Light glass", "Midnight glass")
DEFAULT_THEME = THEME_OPTIONS[0]
THEME_STATE_KEY = "site_theme"


def init_theme_state() -> None:
    """Initialize the selected site theme without persisting secrets."""
    if THEME_STATE_KEY not in st.session_state:
        st.session_state[THEME_STATE_KEY] = DEFAULT_THEME


def current_theme() -> str:
    """Return the selected theme, falling back safely to the light theme."""
    value = st.session_state.get(THEME_STATE_KEY, DEFAULT_THEME)
    return value if value in THEME_OPTIONS else DEFAULT_THEME
