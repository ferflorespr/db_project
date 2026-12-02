"""Shared session guard. Verify the current user's token with the backend."""
from __future__ import annotations

import os

import requests
import streamlit as st

BASE_URL = os.environ["API_BASE_URL"].rstrip("/")

REQUEST_TIMEOUT = (5, 30)


class InvalidSession(Exception):
    pass


class AuthServiceUnavailable(Exception):
    pass


def auth_url(endpoint: str) -> str:
    """Accept a host URL, an /api/v1 base, or an /api/v1/auth base."""
    base = BASE_URL.strip().rstrip("/")
    if base.endswith("/api/v1/auth"):
        return f"{base}/{endpoint}"
    if base.endswith("/api/v1"):
        return f"{base}/auth/{endpoint}"
    return f"{base}/api/v1/auth/{endpoint}"


def clear_session() -> None:
    # Clear this visitor's identity, tokens, form values, and protected data.
    # Do not call st.cache_data.clear(): that affects other visitors too.
    for key in list(st.session_state.keys()):
        del st.session_state[key]


def verify_token(token: str) -> dict:
    """Ask the backend to verify signature, expiry, and account existence."""
    try:
        response = requests.get(
            auth_url("me"),
            headers={"Authorization": f"Bearer {token}"},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise AuthServiceUnavailable("Unable to reach the login service. Please retry.") from exc
    if response.status_code in (401, 403):
        raise InvalidSession("Your session expired or is invalid. Please log in again.")
    if response.status_code != 200:
        raise AuthServiceUnavailable("The login service is unavailable. Please retry.")
    try:
        user = response.json()
    except ValueError as exc:
        raise AuthServiceUnavailable("The login service returned an invalid response.") from exc
    if (
        not isinstance(user, dict)
        or type(user.get("user_id")) is not int
        or user["user_id"] <= 0
        or not isinstance(user.get("email"), str)
        or not user["email"]
    ):
        raise AuthServiceUnavailable("The login service returned an invalid response.")
    return {key: user.get(key) for key in ("user_id", "email", "created_at")}


def remember_user(token: str, user: dict) -> None:
    st.session_state["token"] = token
    st.session_state["user"] = user
    st.session_state["user_email"] = user["email"]
    # Compatibility with the old UI; this flag is NOT an authorization check.
    st.session_state["authenticated"] = True


def require_login() -> dict:
    """Call before protected data retrieval or rendering on every page/rerun."""
    token = st.session_state.get("token")
    if not isinstance(token, str) or not token:
        # A flag left behind by older code must not grant access.
        if st.session_state.get("authenticated") or st.session_state.get("user"):
            clear_session()
        from auth import render_auth
        render_auth()
        st.stop()

    try:
        user = verify_token(token)
    except InvalidSession as exc:
        clear_session()
        st.warning(str(exc))
        from auth import render_auth
        render_auth()
        st.stop()
    except AuthServiceUnavailable as exc:
        # Retain the token for retry, but render NO protected content this run.
        st.error(str(exc))
        st.button("Retry", key="auth_retry")
        st.button("Log out", key="auth_unavailable_logout", on_click=clear_session)
        st.stop()
    remember_user(token, user)
    return user


def render_logout() -> None:
    # Callback runs before the next rerun and hence before require_login().
    st.sidebar.button("Log out", key="auth_logout", on_click=clear_session)
