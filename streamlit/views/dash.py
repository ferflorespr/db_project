import os
from datetime import date

import pandas as pd
import requests
import streamlit as st
from auth_session import require_login, render_logout
from components.road_map import render_roads
from components.latest_ping_map import render_latest_pings
from components.breadcrumb_map import render_breadcrumb

BASE_URL = os.environ["API_BASE_URL"]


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

tab_vehicles, tab_drivers, tab_trips, tab_parking, tab_roads, tab_pings, tab_daily_counts, tab_latest_pings, tab_breadcrumb = (
    st.tabs([
        "Vehicles",
        "Drivers",
        "Trips",
        "Parking Areas",
        "Road Segments",
        "Location Pings",
        "Daily Ping Counts",
        "Latest Vehicle Pings",
        "Vehicle Breadcrumb",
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
  render_roads(BASE_URL, headers)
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

# 7. Daily ping counts
with tab_daily_counts:
  st.subheader("Daily Location Ping Counts")
  st.caption(
      "Dates use UTC calendar days. Days with no pings are omitted, not shown as "
      "zero-count bars. Records with a missing timestamp are excluded from daily "
      "bars and reported separately."
  )
  try:
    response = requests.get(
        f"{BASE_URL.rstrip('/')}/api/v1/location-pings/daily-counts",
        headers=headers,
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("timezone") != "UTC":
      raise ValueError("The daily-count API returned an invalid timezone or response.")
    items = payload.get("items")
    if not isinstance(items, list):
      raise ValueError("The daily-count API returned an invalid items list.")
    parsed_dates = []
    ping_counts = []
    for item in items:
      if (
          not isinstance(item, dict)
          or not isinstance(item.get("date"), str)
          or type(item.get("ping_count")) is not int
          or item["ping_count"] < 0
      ):
        raise ValueError("The daily-count API returned an invalid daily row.")
      parsed_date = date.fromisoformat(item["date"])
      if parsed_date.isoformat() != item["date"]:
        raise ValueError("The daily-count API returned a non-canonical date.")
      parsed_dates.append(parsed_date)
      ping_counts.append(item["ping_count"])
    if parsed_dates != sorted(set(parsed_dates)):
      raise ValueError("The daily-count API returned duplicate or unordered dates.")
    missing_count = payload.get("missing_timestamp_count")
    total_count = payload.get("total_ping_count")
    timestamped_count = payload.get("timestamped_ping_count")
    if any(type(value) is not int or value < 0 for value in (
        missing_count, total_count, timestamped_count
    )):
      raise ValueError("The daily-count API returned invalid total counts.")
    if timestamped_count != sum(ping_counts):
      raise ValueError("The daily-count API totals do not match its daily rows.")
    if total_count != timestamped_count + missing_count:
      raise ValueError("The daily-count API total is inconsistent.")

    daily_counts = pd.DataFrame({
        "Date (UTC)": pd.to_datetime(parsed_dates),
        "Ping count": ping_counts,
    })
    if not daily_counts.empty:
      st.caption("X-axis: UTC calendar date · Y-axis: number of location pings.")
      st.bar_chart(
          daily_counts,
          x="Date (UTC)",
          y="Ping count",
      )
      st.dataframe(
          pd.DataFrame({
              "Date (UTC)": [day.isoformat() for day in parsed_dates],
              "Ping count": ping_counts,
          }),
          use_container_width=True,
          hide_index=True,
      )
    else:
      st.info("No location pings with timestamps are available to chart.")

    st.metric("Total ping records", total_count)
    st.metric("Pings with timestamps", timestamped_count)
    if missing_count:
      st.warning(
          f"{missing_count} ping record(s) have no timestamp and are excluded "
          "from the daily chart."
      )
  except requests.RequestException as e:
    st.error(f"Failed to load daily ping counts from the API: {e}")
  except (TypeError, ValueError, KeyError) as e:
    st.error(f"The daily ping-count response could not be displayed: {e}")
# 7. Latest Vehicle Pings
with tab_latest_pings:
  render_latest_pings(BASE_URL, headers)

# 8. Vehicle Breadcrumb
with tab_breadcrumb:
  render_breadcrumb(BASE_URL, headers)
