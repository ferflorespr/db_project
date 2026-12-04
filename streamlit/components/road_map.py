from html import escape

import folium
import requests
import streamlit as st
from streamlit_folium import st_folium

from services.road_client import PAGE_SIZE, road_page

"""Interactive road map and matching table for the existing dashboard."""
from html import escape
from time import monotonic

import folium
from folium.plugins import Draw
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium

from services.road_client import bbox_from_drawing, fetch_roads, normalize_bbox

CACHE_SECONDS = 60


def validate_bbox(text):
    """Preserve the validation interface used by other map components."""
    normalize_bbox(text or "")


def _clear_bbox():
    st.session_state['road_bbox_input'] = ''
    st.session_state['road_active_bbox'] = None
    _reset_drawing()
    st.session_state.pop('road_view_cache', None)


def _reset_drawing():
    # A fresh component prevents a previous drawing from reapplying on clear.
    st.session_state['road_map_revision'] = st.session_state.get('road_map_revision', 0) + 1


def _refresh():
    st.session_state.pop('road_view_cache', None)


def _load(base_url, bbox, headers):
    # Private per-browser-session cache, keyed by the current authenticated token.
    key = (base_url, bbox, headers.get('Authorization'))
    cached = st.session_state.get('road_view_cache')
    if cached and cached['key'] == key and monotonic() - cached['time'] < CACHE_SECONDS:
        return cached['records']
    records = fetch_roads(base_url, bbox, headers)
    st.session_state['road_view_cache'] = {
        'key': key, 'time': monotonic(), 'records': records,
    }
    return records


def build_map(records, bbox=None):
    road_map = folium.Map(location=[18.201, -67.139], zoom_start=14,
                          tiles='OpenStreetMap', control_scale=True)
    features, rows = [], []
    for road in records:
        road_id = road['road_id']
        name = str(road.get('name') or '').strip() or 'Unknown street'
        speed = road.get('speed_limit_kph')
        speed_label = 'Unknown' if speed is None else f'{speed} km/h'
        features.append({
            'type': 'Feature',
            'geometry': road['geom'],
            'properties': {
                'road_id': escape(str(road_id)),
                'name': escape(name),
                'speed_limit': escape(speed_label),
            },
        })
        rows.append({
            'Road ID': road_id,
            'Street name': name,
            'Speed limit (km/h)': speed,
            'Created at': road.get('created_at'),
        })
    if features:
        layer = folium.GeoJson(
            {'type': 'FeatureCollection', 'features': features},
            name='Road Segments',
            style_function=lambda _: {'color': '#2563eb', 'weight': 4, 'opacity': 0.9},
            highlight_function=lambda _: {'color': '#f59e0b', 'weight': 7, 'opacity': 1},
            tooltip=folium.GeoJsonTooltip(fields=['name', 'speed_limit'],
                                          aliases=['Street:', 'Speed limit:']),
            popup=folium.GeoJsonPopup(fields=['road_id', 'name', 'speed_limit'],
                                      aliases=['Road ID:', 'Street:', 'Speed limit:']),
        ).add_to(road_map)
        if not bbox:
            road_map.fit_bounds(layer.get_bounds(), padding=(15, 15), max_zoom=17)
    if bbox:
        west, south, east, north = map(float, bbox.split(','))
        bounds = [[south, west], [north, east]]
        folium.Rectangle(bounds, color='#f59e0b', weight=2, fill=False,
                         tooltip='Active bounding box', interactive=False).add_to(road_map)
        road_map.fit_bounds(bounds, padding=(15, 15), max_zoom=18)
    Draw(
        export=False,
        position='topleft',
        draw_options={
            'rectangle': {'shapeOptions': {'color': '#f59e0b', 'weight': 2, 'fillOpacity': 0.12}},
            'polyline': False, 'polygon': False, 'circle': False,
            'marker': False, 'circlemarker': False,
        },
        edit_options={'edit': False, 'remove': False},
    ).add_to(road_map)
    return road_map, rows


def render_roads(base_url, headers):
    st.subheader('Road Segments')
    st.caption('Select a blue road to see its street name and speed limit. '
               'Use the rectangle tool on the map and drag to filter automatically.')
    st.session_state.setdefault('road_active_bbox', None)
    st.session_state.setdefault('road_map_revision', 0)
    # Sync the text field before Streamlit creates its widget on this run.
    if 'road_pending_bbox_input' in st.session_state:
        st.session_state['road_bbox_input'] = st.session_state.pop('road_pending_bbox_input')
    with st.form('road_bbox_form'):
        text = st.text_input('Bounding box (west, south, east, north)',
                             key='road_bbox_input',
                             placeholder='-67.16,18.19,-67.12,18.22',
                             help='WGS84: minLon,minLat,maxLon,maxLat. Leave blank for all roads.')
        submitted = st.form_submit_button('Apply filter')
    if submitted:
        try:
            st.session_state['road_active_bbox'] = normalize_bbox(text)
            _refresh()
            _reset_drawing()
        except ValueError as exc:
            st.error(str(exc))
    a, b = st.columns(2)
    a.button('Clear road filter', key='road_clear', on_click=_clear_bbox)
    b.button('Refresh roads', key='road_refresh', on_click=_refresh)
    bbox = st.session_state['road_active_bbox']
    st.caption(f'Active bounding box: {bbox or "None — all roads"}')
    try:
        with st.spinner('Loading road segments from the REST API...'):
            records = _load(base_url, bbox, headers)
            road_map, rows = build_map(records, bbox)
    except (requests.RequestException, ValueError, KeyError, TypeError, IndexError) as exc:
        st.error(f'Unable to display road segments: {exc}')
        return
    st.metric('Matching road segments', len(rows))
    if not rows:
        st.info('No road segments match the selected bounding box.')
    event = st_folium(
        road_map, height=550, use_container_width=True,
        returned_objects=['all_drawings'],
        key=f"road_map_{st.session_state['road_map_revision']}",
    )
    drawings = (event or {}).get('all_drawings') or []
    if drawings:
        try:
            drawn_bbox = bbox_from_drawing(drawings[-1])
            if drawn_bbox and drawn_bbox != bbox:
                st.session_state['road_active_bbox'] = drawn_bbox
                st.session_state['road_pending_bbox_input'] = drawn_bbox
                _refresh()
                _reset_drawing()
                st.rerun()
        except ValueError as exc:
            st.error(str(exc))
    st.subheader('Road Segment Records')
    table = pd.DataFrame(rows, columns=['Road ID', 'Street name',
                                        'Speed limit (km/h)', 'Created at'])
    st.dataframe(table, use_container_width=True, hide_index=True)
    st.caption(f'{len(rows):,} records on both the map and table. '
               'Blank speed limits are unknown. Full road geometry is retained.')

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
