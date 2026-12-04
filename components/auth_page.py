"""Sign-in and account creation surface for the local Streamlit prototype."""

from __future__ import annotations

import html

import streamlit as st

from auth import AUTH_REMEMBERED_EMAIL_KEY, ROLES, authenticate, normalize_email, register_user
from config import CONFIG
from theme import THEME_OPTIONS


def _render_auth_brand(logo_b64: str) -> None:
    logo_html = (
        f'<div class="au-auth-logo"><img src="data:image/webp;base64,{logo_b64}" alt="Alliance University Emblem" /></div>'
        if logo_b64
        else ""
    )
    st.markdown(
        f"""
        <div class="au-auth-brand">
            {logo_html}
            <div>
                <div class="au-auth-kicker">{html.escape(CONFIG.hackathon_badge)}</div>
                <h1>{html.escape(CONFIG.app_title)}</h1>
                <p>{html.escape(CONFIG.app_subtitle)} · Ask questions, inspect evidence, and make decisions from verified data.</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_auth_page(logo_b64: str) -> None:
    """Render the sign-in/create-account gate before the intelligence workspace."""
    _render_auth_brand(logo_b64)

    theme_col = st.columns([3, 1])[1]
    with theme_col:
        st.selectbox("Theme", options=THEME_OPTIONS, key="site_theme")

    st.markdown(
        """
        <div class="au-auth-intro">
            <h2>Welcome back</h2>
            <p>Sign in to open the read-only university intelligence workspace.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    sign_in_tab, create_account_tab = st.tabs(["Sign in", "Create account"])

    with sign_in_tab:
        with st.form("sign_in_form", clear_on_submit=False):
            if "sign_in_email" not in st.session_state and st.session_state.get(AUTH_REMEMBERED_EMAIL_KEY):
                st.session_state["sign_in_email"] = st.session_state[AUTH_REMEMBERED_EMAIL_KEY]
            email = st.text_input("Email address", placeholder="you@university.edu", key="sign_in_email")
            password = st.text_input("Password", type="password", key="sign_in_password")
            remember_email = st.checkbox("Remember my username", value=bool(st.session_state.get(AUTH_REMEMBERED_EMAIL_KEY)))
            submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)

        if submitted:
            if remember_email:
                st.session_state[AUTH_REMEMBERED_EMAIL_KEY] = normalize_email(email)
            else:
                st.session_state[AUTH_REMEMBERED_EMAIL_KEY] = ""
            ok, message = authenticate(email, password)
            if ok:
                st.success(message)
                st.rerun()
            else:
                st.error(message)

        st.caption("New here? Open Create account to set up a session account.")

    with create_account_tab:
        with st.form("create_account_form", clear_on_submit=False):
            full_name = st.text_input("Full name", placeholder="Your name", key="create_full_name")
            new_email = st.text_input("Email address", placeholder="you@university.edu", key="create_email")
            role = st.selectbox("Role", options=ROLES, key="create_role")
            new_password = st.text_input("Password", type="password", key="create_password")
            confirm_password = st.text_input("Confirm password", type="password", key="confirm_password")
            create_submitted = st.form_submit_button("Create account", type="primary", use_container_width=True)

        if create_submitted:
            if new_password != confirm_password:
                st.error("Passwords do not match.")
            else:
                ok, message = register_user(full_name, new_email, new_password, role)
                if ok:
                    st.success(message)
                    st.rerun()
                else:
                    st.error(message)

    st.markdown(
        """
        <div class="au-auth-note">
            <strong>Prototype access</strong>
            <span>Created accounts are saved in a separate local auth store using salted PBKDF2 password hashes. Passwords are never stored as plaintext. Use university SSO or an approved identity provider for production deployment.</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
