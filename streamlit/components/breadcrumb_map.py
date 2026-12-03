"""Protected dashboard component; render after the existing require_login guard."""
from html import escape
import folium
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium
from services.breadcrumb_client import fetch_breadcrumb, trail_runs


def render_breadcrumb(base_url, headers):
    st.subheader('Vehicle Breadcrumb')
    st.caption('Enter ISO 8601 timestamps with timezone (UTC Z or an explicit offset). Both endpoints of the interval are inclusive.')
    owner = (base_url, headers.get('Authorization'))
    if st.session_state.get('breadcrumb_owner') != owner:
        st.session_state.pop('breadcrumb_result', None)
        st.session_state['breadcrumb_owner'] = owner
    with st.form('breadcrumb_form'):
        vehicle = st.text_input('Vehicle ID', value='1')
        c1, c2 = st.columns(2)
        start = c1.text_input('Start timestamp', placeholder='2026-02-22T00:00:00Z')
        end = c2.text_input('End timestamp', placeholder='2026-02-22T23:59:59Z')
        submitted = st.form_submit_button('Show breadcrumb')
    if submitted:
        st.session_state.pop('breadcrumb_result', None)
        try:
            with st.spinner('Retrieving vehicle pings and trips...'):
                st.session_state['breadcrumb_result'] = fetch_breadcrumb(base_url, headers, vehicle, start, end)
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            st.error(f'Unable to load breadcrumb: {exc}')
    result = st.session_state.get('breadcrumb_result')
    if result is None:
        return
    rows = result['rows']
    st.caption(f"Vehicle {result['vehicle_id']} | {result['from_ts']} to {result['to_ts']} | {len(rows)} pings")
    if not rows:
        st.info('No location pings in the requested time interval.')
        return
    trip_ids = sorted({tid for row in rows for tid in row['trip_ids']})
    st.write('Matching trip IDs: ' + (', '.join(map(str, trip_ids)) if trip_ids else 'None'))
    st.caption('Trip IDs are inferred by matching vehicle and recorded trip time interval. Unmatched or ambiguous pings are shown individually, without connecting unrelated trips.')
    if len(rows) == 1:
        st.info('Only one ping matches this interval. A point is shown instead of a line.')
    ambiguous = sum(len(r['trip_ids']) > 1 for r in rows)
    unmatched = sum(not r['trip_ids'] for r in rows)
    if ambiguous or unmatched:
        st.info(f'{unmatched} pings have no matching trip. {ambiguous} pings match overlapping trip intervals.')
    m = folium.Map(location=[rows[0]['lat'], rows[0]['lon']], zoom_start=15)
    colors = ['#2563eb', '#7c3aed', '#0d9488', '#c2410c', '#be185d']
    palette = {tid: colors[i % len(colors)] for i, tid in enumerate(trip_ids)}
    for run in trail_runs(rows):
        if len(run) > 1:
            tid = run[0]['trip_id']
            folium.PolyLine([(r['lat'], r['lon']) for r in run], color=palette[tid], weight=5,
                            tooltip=f'Trip {tid}').add_to(m)
    for i, r in enumerate(rows):
        label = ', '.join(map(str, r['trip_ids'])) or 'None'
        fields = {'Vehicle ID': r['vehicle_id'], 'Ping ID': r['ping_id'], 'Timestamp': r['ts'],
                  'Speed (km/h)': r.get('speed_kph'), 'Trip IDs': label, 'Association': r['trip_association']}
        popup = '<br>'.join(f'<b>{escape(k)}</b>: {escape(str(v if v is not None else "N/A"))}' for k, v in fields.items())
        color = '#16a34a' if i == 0 else ('#dc2626' if i == len(rows)-1 else palette.get(r['trip_id'], '#64748b'))
        role = 'Start / End' if len(rows) == 1 else ('Start' if i == 0 else ('End' if i == len(rows)-1 else 'Ping'))
        folium.CircleMarker([r['lat'], r['lon']], radius=7 if i in (0, len(rows)-1) else 3,
                           color=color, fill=True, fill_opacity=0.9, tooltip=f'{role}: {r["ping_id"]}',
                           popup=folium.Popup(popup, max_width=320)).add_to(m)
    if len(rows) > 1:
        m.fit_bounds([(r['lat'], r['lon']) for r in rows], max_zoom=17)
    st.caption('Green: first ping. Red: last ping. Colored lines: uniquely matched trip runs. Gray: unmatched or ambiguous ping.')
    st_folium(m, height=520, use_container_width=True, returned_objects=[], key='breadcrumb_map')
    st.dataframe(pd.DataFrame([{'vehicle_id': r['vehicle_id'], 'ping_id': r['ping_id'], 'ts': r['ts'],
                                'speed_kph': r.get('speed_kph'), 'trip_ids': ', '.join(map(str, r['trip_ids'])) or 'None',
                                'association': r['trip_association'], 'latitude': r['lat'], 'longitude': r['lon']}
                               for r in rows]), hide_index=True, use_container_width=True)
