import os

BASE_URL = os.environ["API_BASE_URL"]
import pandas as pd
import requests
import streamlit as st
from auth_session import require_login, render_logout
from breadcrumb_panel import render_breadcrumbs


st.set_page_config(
    page_title="Car Tracking Dashboard",
    layout="wide",
)

# Stop here unless the API verifies the user's token.
user = require_login()
render_logout()

# Protected content starts here.
st.title("Car Tracking Dashboard")
st.caption(f"Signed in as {user['email']}")

# Use these headers with your feature-specific API requests.
headers = {
    "Authorization": f"Bearer {st.session_state['token']}"
}

# Add your maps, tables, and charts below.
# Helper function to fetch data from your API
@st.cache_data(ttl=30)
def fetch_items(endpoint: str, limit: int = 50):
  url = f"{BASE_URL}{endpoint}"

  response = requests.get(
    url,
    headers=headers,
    params={"limit": limit},
    timeout=30
  )

  response.raise_for_status()
  data = response.json()

  return data.get("items", data)

# --- Sidebar: Health Check & Controls ---
with st.sidebar:
  st.header("API Status")
  if st.button("Check /health"):
    try:
      res = requests.get(f"{BASE_URL}/health", timeout=30)
      res.raise_for_status()
      st.success(f"Online: {res.json()}")
    except Exception as e:
      st.error(f"Offline or Waking Up: {e}")

  if st.button("Refresh Data"):
    st.rerun()

# --- Main Tabs for Each Resource ---
tab_vehicles, tab_drivers, tab_trips, tab_parking, tab_roads, tab_pings, tab_breadcrumbs = (
    st.tabs([
        "Vehicles",
        "Drivers",
        "Trips",
        "Parking Areas",
        "Road Segments",
        "Location Pings",
        "Breadcrumb Trails",
    ])
)

# 1. Vehicles
with tab_vehicles:
  st.subheader("Vehicles")
  try:
    vehicles = fetch_items("/api/v1/vehicles", limit=100)
    if vehicles:
      st.dataframe(pd.DataFrame(vehicles), use_container_width=True, hide_index=True)
    else:
      st.info("No vehicles found in the database.")
  except Exception as e:
    st.error(f"Failed to load vehicles: {e}")


# 2. Drivers
with tab_drivers:
  st.subheader("Drivers")
  try:
    drivers = fetch_items("/api/v1/drivers", limit=100)
    if drivers:
      st.dataframe(pd.DataFrame(drivers), use_container_width=True, hide_index=True)
    else:
      st.info("No drivers found.")
  except Exception as e:
    st.error(f"Failed to load drivers: {e}")

# 3. Trips
with tab_trips:
  st.subheader("Trips")
  try:
    trips = fetch_items("/api/v1/trips", limit=100)
    if trips:
      df_trips = pd.DataFrame(trips)
      # Quick metric summary
      col1, col2 = st.columns(2)
      col1.metric("Total Trips Loaded", len(df_trips))
      if "distance_km" in df_trips.columns:
        col2.metric(
            "Total Distance (km)", f"{df_trips['distance_km'].sum():.2f}"
        )
      st.dataframe(df_trips, use_container_width=True, hide_index=True)
    else:
      st.info("No trips found.")
  except Exception as e:
    st.error(f"Failed to load trips: {e}")

# 4. Parking Areas
with tab_parking:
  st.subheader("Parking Areas")
  try:
    parking = fetch_items("/api/v1/parking-areas", limit=100)
    if parking:
      st.dataframe(pd.DataFrame(parking), use_container_width=True, hide_index=True)
    else:
      st.info("No parking areas found.")
  except Exception as e:
    st.error(f"Failed to load parking areas: {e}")

# 5. Road Segments
with tab_roads:
  st.subheader("Road Segments")
  try:
    roads = fetch_items("/api/v1/road-segments", limit=100)
    if roads:
      st.dataframe(pd.DataFrame(roads), use_container_width=True, hide_index=True)
    else:
      st.info("No road segments found.")
  except Exception as e:
    st.error(f"Failed to load road segments: {e}")

# 6. Location Pings
with tab_pings:
  st.subheader("Recent Location Pings")
  try:
    pings = fetch_items("/api/v1/location-pings", limit=100)
    if pings:
      st.dataframe(pd.DataFrame(pings), use_container_width=True, hide_index=True)
    else:
      st.info("No location pings found.")
  except Exception as e:
    st.error(f"Failed to load location pings: {e}")

with tab_breadcrumbs:
  render_breadcrumbs()