import os

import folium
import pandas as pd
import requests
import streamlit as st

from streamlit_folium import st_folium
from auth_session import require_login, render_logout


BASE_URL = os.environ["API_BASE_URL"].rstrip("/")
PARKING_URL = f"{BASE_URL}/api/v1/parking-areas"

st.set_page_config(
    page_title="Map Selector",
    layout="wide",
)

# Authentication
user = require_login()
render_logout()

headers = {
    "Authorization": f"Bearer {st.session_state['token']}"
}


# ==========================================
# PARKING AREA API
# ==========================================

def fetch_parking_areas(bbox=None):
    areas = []
    seen_ids = set()

    limit = 100
    offset = 0

    while True:

        params = {
            "limit": limit,
            "offset": offset
        }

        if bbox:
            params["bbox"] = bbox

        response = requests.get(
            PARKING_URL,
            params=params,
            headers=headers,
            timeout=30
        )

        response.raise_for_status()

        payload = response.json()
        items = payload["items"]

        if not items:
            break

        for area in items:

            area_id = area["parking_area_id"]

            if area_id in seen_ids:
                raise ValueError(
                    "Duplicate parking area during pagination."
                )

            seen_ids.add(area_id)

            # Retrieve geometry if missing from collection
            if not area.get("geom"):

                detail = requests.get(
                    f"{PARKING_URL}/{area_id}",
                    headers=headers,
                    timeout=30
                )

                detail.raise_for_status()
                area = detail.json()

            geometry = area.get("geom")

            if not isinstance(geometry, dict) or (
                geometry.get("type")
                not in ("Polygon", "MultiPolygon")
            ) or not geometry.get("coordinates"):
                raise ValueError(
                    f"Invalid geometry for parking area {area_id}"
                )

            if area["parking_area_id"] != area_id:
                raise ValueError("Parking area ID mismatch.")

            areas.append(area)

        offset += len(items)

    return areas


# ==========================================
# BOUNDING BOX VALIDATION
# ==========================================

def validate_bbox(value):

    if not value.strip():
        return None

    coordinates = [
        float(x.strip())
        for x in value.split(",")
    ]

    if len(coordinates) != 4:
        raise ValueError("Enter exactly four coordinates.")

    min_lon, min_lat, max_lon, max_lat = coordinates

    if not (
        -180 <= min_lon < max_lon <= 180
        and -90 <= min_lat < max_lat <= 90
    ):
        raise ValueError("Invalid coordinate ranges.")

    return ",".join(map(str, coordinates))


# ==========================================
# PARKING AREA INTERFACE
# ==========================================

st.header("Parking Areas")

st.caption(
    "Explore parking areas and filter them "
    "using geographic coordinates."
)

if "parking_bbox" not in st.session_state:
    st.session_state["parking_bbox"] = None


def clear_parking_filter():
    st.session_state["parking_bbox"] = None
    st.session_state["parking_bbox_input"] = ""


# Bounding box form
with st.form("parking_filter_form"):

    bbox_input = st.text_input(
        "Bounding Box",
        placeholder="-67.2100,18.1800,-67.1200,18.2600",
        help="minLon,minLat,maxLon,maxLat",
        key="parking_bbox_input"
    )

    submitted = st.form_submit_button("Apply Filter")


if submitted:

    try:
        st.session_state["parking_bbox"] = validate_bbox(
            bbox_input
        )

    except ValueError:
        st.error(
            "Invalid bounding box. Enter four valid "
            "coordinates in minLon,minLat,maxLon,maxLat order."
        )
        st.stop()


st.button(
    "Clear Filter",
    on_click=clear_parking_filter
)

bbox = st.session_state["parking_bbox"]

st.caption(f"Active filter: {bbox or 'None'}")


# ==========================================
# RETRIEVE PARKING DATA
# ==========================================

try:

    with st.spinner("Loading parking areas..."):

        parking_areas = fetch_parking_areas(bbox)

except (requests.RequestException, ValueError, KeyError):

    st.error("Unable to retrieve parking areas from the API.")
    st.stop()


st.metric(
    "Parking Areas Found",
    len(parking_areas)
)


# ==========================================
# INTERACTIVE MAP
# ==========================================

m = folium.Map(
    location=[18.1150, -66.9600],
    zoom_start=12,
    tiles="OpenStreetMap"
)


features = []

for area in parking_areas:

    features.append({

        "type": "Feature",

        "geometry": area["geom"],

        "properties": {
            "parking_area_id": area["parking_area_id"],
            "name": area.get("name") or "Unknown",
            "capacity": (
                area["capacity"]
                if area.get("capacity") is not None
                else "Unknown"
            )
        }
    })


if features:

    parking_layer = folium.GeoJson(

        {
            "type": "FeatureCollection",
            "features": features
        },

        style_function=lambda feature: {
            "color": "#2563eb",
            "weight": 2,
            "fillColor": "#60a5fa",
            "fillOpacity": 0.5
        },

        highlight_function=lambda feature: {
            "weight": 4,
            "fillOpacity": 0.8
        },

        popup=folium.GeoJsonPopup(

            fields=[
                "parking_area_id",
                "name",
                "capacity"
            ],

            aliases=[
                "Parking ID:",
                "Name:",
                "Capacity:"
            ]
        ),

        tooltip=folium.GeoJsonTooltip(
            fields=["parking_area_id"],
            aliases=["Parking ID:"]
        )

    ).add_to(m)

    m.fit_bounds(parking_layer.get_bounds())

else:

    st.info("No parking areas match the selected filter.")


# Display active bounding box
if bbox:

    min_lon, min_lat, max_lon, max_lat = map(
        float, bbox.split(",")
    )

    bounds = [
        [min_lat, min_lon],
        [max_lat, max_lon]
    ]

    folium.Rectangle(
        bounds=bounds,
        color="orange",
        weight=3,
        fill=False,
        tooltip="Active Bounding Box"
    ).add_to(m)

    m.fit_bounds(bounds)


st_folium(
    m,
    height=500,
    use_container_width=True,
    returned_objects=[],
    key="parking_map"
)


# ==========================================
# MATCHING PARKING TABLE
# ==========================================

st.subheader("Parking Area Records")

df = pd.DataFrame(

    [
        {
            "Parking ID": area["parking_area_id"],
            "Name": area.get("name"),
            "Capacity": area.get("capacity")
        }

        for area in parking_areas
    ],

    columns=[
        "Parking ID",
        "Name",
        "Capacity"
    ]
)

st.dataframe(
    df,
    use_container_width=True,
    hide_index=True
)

st.caption(
    f"Displaying {len(df)} parking areas "
    "on both the map and table."
)