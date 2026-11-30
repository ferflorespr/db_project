from config import BASE_URL
import requests
import streamlit as st


st.title("Welcome to Road Database")

login_tab, signup_tab = st.tabs(["Login", "Sign Up"])

# --- LOGIN TAB ---
with login_tab:
    with st.form("login_form"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log In", use_container_width=True)

        if submitted:
            if not email or not password:
                st.warning("Please enter both email and password.")
            else:
                try:
                    # Replace with your actual Cloud API login endpoint
                    res = requests.post(
                        f"{BASE_URL}/login",
                        json={"email": email, "password": password},
                        timeout=10,
                    )
                    if res.status_code == 200:
                        data = res.json()
                        st.session_state["authenticated"] = True
                        st.session_state["user_email"] = email
                        st.session_state["token"] = data.get("access_token")
                        st.rerun()
                    else:
                        st.error("Invalid email or password.")
                except requests.exceptions.RequestException as e:
                    st.error(f"Connection error: {e}")

# --- SIGN UP TAB ---
with signup_tab:
    with st.form("signup_form"):
        new_email = st.text_input("Email")
        new_password = st.text_input("Password", type="password")
        confirm_password = st.text_input("Confirm Password", type="password")
        register = st.form_submit_button("Create Account", use_container_width=True)

        if register:
            if not new_email or not new_password:
                st.warning("All fields are required.")
            elif new_password != confirm_password:
                st.error("Passwords do not match.")
            else:
                try:
                    # Replace with your actual Cloud API signup endpoint
                    res = requests.post(
                        f"{BASE_URL}/signup",
                        json={"email": new_email, "password": new_password},
                        timeout=10,
                    )
                    if res.status_code in (200, 201):
                        st.success("Account created! Switch to the Login tab to sign in.")
                    else:
                        st.error(res.json().get("detail", "Registration failed."))
                except requests.exceptions.RequestException as e:
                    st.error(f"Connection error: {e}")
