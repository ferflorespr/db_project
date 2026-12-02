import os

BASE_URL = os.environ["API_BASE_URL"]
import folium
import requests
from streamlit_folium import st_folium
import streamlit as st

from auth_session import require_login, render_logout
from components.road_map import render_roads

st.set_page_config(
    page_title="Map Selector",
    layout="wide",
)

# Verify authentication before loading or displaying map data.
user = require_login()
render_logout()

st.header("Map Selector")

headers = {
    "Authorization": f"Bearer {st.session_state['token']}"
}

mode = st.radio("Map view", ["Road segments", "Coordinate lookup"], horizontal=True)
if mode == "Road segments":
    render_roads(BASE_URL, headers)
    st.stop()


# 1. Initialize OpenStreetMap centered near PR-355 / PR-397
m = folium.Map(location=[18.1150, -66.9600], zoom_start=13, tiles="OpenStreetMap")

# Optional: Add Lat/Lng popup helper on click
m.add_child(folium.LatLngPopup())

# 2. Render interactive map & capture user click events
map_data = st_folium(m, height=450, width="100%", returned_objects=["last_clicked"])

# 3. Handle map selection & trigger Cloud API request
if map_data and map_data.get("last_clicked"):
  lat = map_data["last_clicked"]["lat"]
  lon = map_data["last_clicked"]["lng"]

  st.subheader("Selected Coordinates")
  st.write(f"**Latitude:** `{lat:.6f}` | **Longitude:** `{lon:.6f}`")

  # Replace with your actual Cloud API endpoint
  API_URL = BASE_URL

  with st.spinner("Fetching nearest road segment from Cloud API..."):
    try:
      response = requests.get(
        API_URL,
        params={"lat": lat, "lon": lon},
        timeout=10
      )
      response.raise_for_status()
      api_result = response.json()

      # 4. Render API response in the UI
      st.success("API Response Received")
      st.json(api_result)  # Or st.dataframe(api_result, hide_index=True)

    except requests.exceptions.RequestException as e:
      st.error(f"API request failed: {e}")
else:
  st.info("Click anywhere on the OpenStreetMap to select a location and query the API.")
