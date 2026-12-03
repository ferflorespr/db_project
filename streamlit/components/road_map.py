from html import escape

import folium
import requests
import streamlit as st
from streamlit_folium import st_folium

from services.road_client import PAGE_SIZE, road_page


def change_page(delta):
    st.session_state.road_page += delta


def clear_bbox():
    st.session_state.road_bbox = ""
    st.session_state.road_page = 0


def first_page():
    st.session_state.road_page = 0


def validate_bbox(text):
    if not text:
        return
    try:
        west, south, east, north = map(float, text.split(","))
    except ValueError:
        raise ValueError("Enter four numbers in west, south, east, north order.") from None
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("Use valid coordinates with west < east and south < north.")


def build_map(records):
    road_map = folium.Map(tiles="OpenStreetMap")
    rows = []
    for road in records:
        geom = road.get("geom") or {}
        points = geom.get("coordinates") or []
        if geom.get("type") != "LineString" or len(points) < 2:
            raise ValueError(f"Road {road['road_id']} has no usable line geometry.")
        name = (road.get("name") or "").strip() or "Unknown street"
        speed = road.get("speed_limit_kph")
        speed_label = "Unknown" if speed is None else f"{speed} km/h"
        road_id = int(road["road_id"])
        # Embed text in an iframe so street names never become executable markup.
        popup = folium.Popup(folium.IFrame(
            html=f"<b>Road {road_id}</b><br>{escape(name)}<br>Speed limit: {escape(speed_label)}",
            width=230, height=85,
        ))
        folium.PolyLine(
            [(point[1], point[0]) for point in points],
            weight=6, opacity=0.85, tooltip=f"Road {road_id}", popup=popup,
        ).add_to(road_map)
        rows.append({"road_id": road_id, "name": name, "speed_limit_kph": speed, "created_at": road.get("created_at")})
    road_map.fit_bounds(road_map.get_bounds(), padding=(20, 20), max_zoom=17)
    return road_map, rows


def render_roads(base_url, headers):
    st.subheader("Road Segments")
    st.session_state.setdefault("road_page", 0)
    bbox = st.text_input(
        "Bounding box (west, south, east, north)", key="road_bbox",
        placeholder="-67.16, 18.19, -67.12, 18.22", on_change=first_page,
    ).strip()
    st.button("Clear road filter", on_click=clear_bbox)
    page = st.session_state.road_page
    try:
        validate_bbox(bbox)
        records, total = road_page(base_url, bbox, page, headers)
        if page and page * PAGE_SIZE >= total:
            first_page()
            st.rerun()
        if not records:
            st.info("No matching road segments.")
            return
        road_map, rows = build_map(records)
    except (ValueError, KeyError, TypeError, IndexError, requests.RequestException) as error:
        st.error(f"Unable to display roads. {error}")
        return

    start = page * PAGE_SIZE
    st.caption(f"Roads {start + 1}–{start + len(rows)} of {total}. Click a line for details.")
    st_folium(road_map, key=f"road_map_{bbox}_{page}", height=430,
              use_container_width=True, returned_objects=[])
    st.dataframe(rows, hide_index=True, use_container_width=True)
    previous, following = st.columns(2)
    previous.button("Previous roads", disabled=page == 0, on_click=change_page, args=(-1,))
    following.button("Next roads", disabled=start + len(rows) >= total,
                     on_click=change_page, args=(1,))
