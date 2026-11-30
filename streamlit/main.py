import streamlit as st

st.set_page_config(page_title="Road Database App", layout="wide")

# Initialize session state variables
if "authenticated" not in st.session_state:
  st.session_state["authenticated"] = False


def logout():
  st.session_state["authenticated"] = False
  st.session_state.pop("token", None)
  st.session_state.pop("user_email", None)
  st.rerun()


# Define pages
auth_page = st.Page("views/auth.py", title="Account Access", icon=":material/lock:")
segments_page = st.Page("views/dash.py", title="Car Tracking Dashboard", icon=":material/table_rows:", default=True)
map_page = st.Page("views/map.py", title="Map Selector", icon=":material/map:")

# Route based on authentication status
if not st.session_state["authenticated"]:
  pg = st.navigation([auth_page])
else:
  with st.sidebar:
    st.write(f"Signed in as **{st.session_state.get('user_email', 'User')}**")
    if st.button("Log Out", icon=":material/logout:", use_container_width=True):
      logout()

  pg = st.navigation([segments_page, map_page])

pg.run()

