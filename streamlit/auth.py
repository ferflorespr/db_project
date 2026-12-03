"""Login/signup page. Also importable via render_auth() without rendering UI."""
from __future__ import annotations

import requests
import streamlit as st

from auth_session import  (
    REQUEST_TIMEOUT,
    AuthServiceUnavailable,
    InvalidSession,
    auth_url,
    clear_session,
    remember_user,
    render_logout,
    require_login,
    verify_token,
)


def _login(email: str, password: str) -> None:
    try:
        response = requests.post(
            auth_url("login"),
            json={"email": email, "password": password},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException:
        st.error("Unable to reach the login service. Please retry.")
        return
    if response.status_code == 401:
        st.error("Invalid email or password.")
        return
    if response.status_code in (400, 422):
        st.error("Check your email address and password format.")
        return
    if response.status_code == 429:
        st.error("Too many attempts. Please try again later.")
        return
    if response.status_code != 200:
        st.error("Login is unavailable. Please try again later.")
        return
    try:
        data = response.json()
    except ValueError:
        st.error("The login service returned an invalid response.")
        return
    token = data.get("access_token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        st.error("The login service did not return a valid token.")
        return
    try:
        user = verify_token(token)
    except (InvalidSession, AuthServiceUnavailable) as exc:
        st.error(str(exc))
        return
    # Start the new authenticated session without stale data from an older user.
    clear_session()
    remember_user(token, user)
    st.rerun()


def _signup(email: str, password: str) -> None:
    try:
        response = requests.post(
            auth_url("signup"),
            json={"email": email, "password": password},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException:
        st.error("Could not confirm account creation. If it already succeeded, try logging in.")
        return
    if response.status_code == 201:
        st.success("Account created! Switch to the Login tab to sign in.")
    elif response.status_code == 409:
        st.error("An account with this email already exists. Please log in.")
    elif response.status_code in (400, 422):
        st.error("Enter a valid email and a password between 15 and 128 characters.")
    elif response.status_code == 429:
        st.error("Too many attempts. Please try again later.")
    elif response.status_code == 503:
        try:
            detail = response.json().get("detail")
        except (ValueError, AttributeError):
            detail = None

        if detail == "Authentication is not configured":
            st.error(
                "Authentication is not configured on the server."
            )
        else:
            st.error(
                "Server temporarily unavailable. Please try again."
            )


def render_auth() -> None:
    st.title("Welcome to Road Database")
    login_tab, signup_tab = st.tabs(["Login", "Sign Up"])

    with login_tab:
        with st.form("login_form", clear_on_submit=True):
            email = st.text_input("Email", key="login_email")
            password = st.text_input("Password", type="password", key="login_password")
            submitted = st.form_submit_button("Log In", use_container_width=True)
        if submitted:
            email = email.strip().lower()
            if not email or not password:
                st.warning("Please enter both email and password.")
            elif len(password) > 128:
                st.warning("Password must not exceed 128 characters.")
            else:
                with st.spinner("Signing in..."):
                    _login(email, password)

    with signup_tab:
        with st.form("signup_form", clear_on_submit=True):
            new_email = st.text_input("Email", key="signup_email")
            new_password = st.text_input(
                "Password", type="password", key="signup_password",
                help="Use 15–128 characters.",
            )
            confirm_password = st.text_input(
                "Confirm Password", type="password", key="signup_confirmation",
            )
            register = st.form_submit_button("Create Account", use_container_width=True)
        if register:
            new_email = new_email.strip().lower()
            if not new_email or not new_password or not confirm_password:
                st.warning("All fields are required.")
            elif new_password != confirm_password:
                st.error("Passwords do not match.")
            elif not 15 <= len(new_password) <= 128:
                st.warning("Password must contain between 15 and 128 characters.")
            else:
                with st.spinner("Creating account..."):
                    _signup(new_email, new_password)


if __name__ == "__main__":
    # Supports running this file as a page; application routing is separate.
    if st.session_state.get("token"):
        current_user = require_login()
        render_logout()
        st.success(f"Signed in as {current_user['email']}. Open a page from the menu.")
    else:
        render_auth()
