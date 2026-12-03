from html import escape

import folium
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium

from components.road_map import validate_bbox
from services.latest_ping_client import fetch_latest_pings

FIELDS = ['vehicle_id', 'plate_number', 'ping_id', 'ts', 'speed_kph']


def clear_bbox():
    st.session_state['latest_ping_bbox'] = ''


def build_map(records, bbox=''):
    m = folium.Map(location=[18.22, -66.5], zoom_start=8)
    points = []
    rows = []
    for record in records:
        geom = record['geom'] or {}
        coords = geom.get('coordinates', [])
        if geom.get('type') != 'Point' or len(coords) < 2:
            raise ValueError(f"Ping {record['ping_id']} has no usable Point geometry.")
        lon, lat = map(float, coords[:2])
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError(f"Ping {record['ping_id']} has invalid coordinates.")
        row = {field: record[field] for field in FIELDS}
        speed = row['speed_kph']
        speed_label = 'Unknown' if speed is None else f'{speed} km/h'
        details = [
            ('Vehicle ID', row['vehicle_id']),
            ('Plate number', row['plate_number']),
            ('Ping ID', row['ping_id']),
            ('Timestamp', row['ts']),
            ('Speed', speed_label),
        ]
        html = '<br>'.join(f'<b>{label}:</b> {escape(str(value if value is not None else "Unknown"))}'
                           for label, value in details)
        popup = folium.Popup(folium.IFrame(html=html, width=290, height=130))
        folium.Marker([lat, lon], tooltip=f"Vehicle {int(row['vehicle_id'])}",
                      popup=popup,
                      icon=folium.Icon(color='green', icon='car-side', prefix='fa')).add_to(m)
        points.append([lat, lon])
        rows.append(row)
    if bbox:
        west, south, east, north = map(float, bbox.split(','))
        bounds = [[south, west], [north, east]]
        folium.Rectangle(bounds=bounds, color='red', weight=2, fill=False).add_to(m)
        m.fit_bounds(bounds, max_zoom=17)
    elif points:
        m.fit_bounds(points, padding=(20, 20), max_zoom=17)
    return m, rows


def render_latest_pings(base_url, headers):
    st.subheader('Latest Vehicle Locations')
    bbox = st.text_input('Bounding box (west, south, east, north)',
                         key='latest_ping_bbox',
                         placeholder='-67.16, 18.19, -67.12, 18.22').strip()
    st.button('Clear location filter', key='latest_ping_clear', on_click=clear_bbox)
    try:
        validate_bbox(bbox)
        records = fetch_latest_pings(base_url, headers, bbox)
        m, rows = build_map(records, bbox)
    except (ValueError, KeyError, TypeError, IndexError, requests.RequestException) as exc:
        st.error(f'Unable to display latest locations. {exc}')
        return
    st.caption(f'{len(rows)} vehicles. Click a marker for details.')
    if not rows:
        st.info('No matching latest vehicle locations.')
    st_folium(m, key=f'latest_ping_map_{bbox}', height=430,
              use_container_width=True, returned_objects=[])
    st.dataframe(pd.DataFrame(rows, columns=FIELDS), hide_index=True,
                 use_container_width=True)
