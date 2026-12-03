from __future__ import annotations

import folium
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium

from auth_session import BASE_URL
from breadcrumb_utils import (
    associate_pings,
    fetch_all_pages,
    geojson_point,
    parse_interval,
)


def render_breadcrumbs() -> None:
    st.header("Vehicle Breadcrumb Trails")
    st.caption(
        "Enter RFC 3339 timestamps with a timezone. Values are normalized to UTC; "
        "the requested interval includes both its start and end."
    )
    st.caption(
        "Trip associations are inferred from trip time windows: one match is assigned, "
        "no match is unassigned, and multiple matches are ambiguous."
    )

    headers = {"Authorization": f"Bearer {st.session_state['token']}"}

    with st.form("breadcrumb_request"):
        vehicle_id = st.number_input("Vehicle ID", min_value=1, step=1)
        start_text = st.text_input(
            "Start timestamp",
            placeholder="2026-12-02T08:00:00-04:00",
        )
        end_text = st.text_input(
            "End timestamp",
            placeholder="2026-12-02T10:00:00-04:00",
        )
        submitted = st.form_submit_button("Retrieve breadcrumb trail")

    if not submitted:
        return

    try:
        _, _, from_ts, to_ts = parse_interval(start_text, end_text)
    except ValueError as exc:
        st.error(str(exc))
        return

    vehicle_id = int(vehicle_id)
    params = {"from_ts": from_ts, "to_ts": to_ts}
    try:
        with st.spinner("Retrieving all matching pings and trips..."):
            pings = fetch_all_pages(
                f"{BASE_URL.rstrip('/')}/api/v1/vehicles/{vehicle_id}/pings",
                headers,
                params,
                id_field="ping_id",
                expected_vehicle_id=vehicle_id,
            )
            trips = fetch_all_pages(
                f"{BASE_URL.rstrip('/')}/api/v1/vehicles/{vehicle_id}/trips",
                headers,
                params,
                id_field="trip_id",
                expected_vehicle_id=vehicle_id,
            )
    except requests.HTTPError as exc:
        response = exc.response
        if response is not None and response.status_code == 404:
            st.error(f"Vehicle {vehicle_id} does not exist.")
        else:
            detail = None
            if response is not None:
                try:
                    detail = response.json().get("detail")
                except (ValueError, AttributeError):
                    detail = None
            if detail:
                st.error(f"The API rejected the request: {detail}")
            else:
                st.error("The API could not retrieve this breadcrumb request.")
        return
    except (requests.RequestException, ValueError, KeyError) as exc:
        st.error(f"Unable to retrieve a complete breadcrumb result: {exc}")
        return

    if not pings:
        st.info("No location pings match this vehicle and time interval.")
        return

    try:
        matched_pings = associate_pings(pings, trips)
    except ValueError as exc:
        st.error(f"The API returned invalid timestamp data: {exc}")
        return

    st.caption(
        f"Vehicle {vehicle_id} · UTC interval {from_ts} through {to_ts} (inclusive)"
    )
    unique_trip_ids = sorted(
        {ping["trip_id"] for ping in matched_pings if ping["trip_status"] == "assigned"}
    )
    ambiguous_count = sum(ping["trip_status"] == "ambiguous" for ping in matched_pings)
    unassigned_count = sum(ping["trip_status"] == "unassigned" for ping in matched_pings)
    metric_columns = st.columns(3)
    metric_columns[0].metric("Matching pings", len(matched_pings))
    metric_columns[1].metric("Associated trip IDs", len(unique_trip_ids))
    metric_columns[2].metric(
        "Unassigned / ambiguous", f"{unassigned_count} / {ambiguous_count}"
    )

    trip_counts = {trip_id: 0 for trip_id in (trip["trip_id"] for trip in trips)}
    for ping in matched_pings:
        if ping["trip_status"] == "assigned":
            trip_counts[ping["trip_id"]] += 1
    if trips:
        st.subheader("Trips overlapping the requested interval")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Trip ID": trip["trip_id"],
                        "Start (UTC)": trip.get("start_ts"),
                        "End (UTC)": trip.get("end_ts"),
                        "Distance (km)": trip.get("distance_km"),
                        "Uniquely associated pings": trip_counts[trip["trip_id"]],
                    }
                    for trip in trips
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
    if any(trip.get("start_ts") is None or trip.get("end_ts") is None for trip in trips):
        st.warning(
            "Some returned trips have incomplete time bounds and cannot be associated "
            "with pings by time."
        )

    st.subheader("Chronological pings")
    ping_rows = []
    map_points = []
    for ping in matched_pings:
        point = geojson_point(ping.get("geom"))
        if point is not None:
            map_points.append((ping, point))
        if ping["trip_status"] == "assigned":
            association = f"Trip {ping['trip_id']}"
        elif ping["trip_status"] == "ambiguous":
            association = "Ambiguous: " + ", ".join(map(str, ping["associated_trip_ids"]))
        else:
            association = "Unassigned"
        ping_rows.append(
            {
                "Ping ID": ping["ping_id"],
                "Timestamp (UTC)": ping["ts"],
                "Trip association": association,
                "Speed (km/h)": ping.get("speed_kph"),
                "Heading (degrees)": ping.get("heading_deg"),
                "Latitude": point[0] if point else None,
                "Longitude": point[1] if point else None,
            }
        )

    st.dataframe(pd.DataFrame(ping_rows), use_container_width=True, hide_index=True)

    if not map_points:
        st.info("No valid point geometries were returned, so the trail cannot be mapped.")
        return
    if len(map_points) < len(matched_pings):
        st.warning("Pings with invalid point geometry are listed but omitted from the map.")

    palette = ["#2563eb", "#16a34a", "#9333ea", "#0891b2", "#db2777", "#ca8a04"]
    trip_colors = {
        trip_id: palette[index % len(palette)]
        for index, trip_id in enumerate(sorted(trip_counts))
    }
    trip_legend = " · ".join(
        f"Trip {trip_id}: {color}" for trip_id, color in trip_colors.items()
    )
    st.caption(
        f"Map legend — {trip_legend or 'No associated trips'}; "
        "orange markers are ambiguous and gray markers are unassigned. "
        "Lines connect only pings assigned to the same trip."
    )
    center = [
        sum(point[0] for _, point in map_points) / len(map_points),
        sum(point[1] for _, point in map_points) / len(map_points),
    ]
    map_view = folium.Map(location=center, zoom_start=13, tiles="OpenStreetMap")

    trip_points: dict[int, list[tuple[dict, list[float] | None]]] = {}
    for ping in matched_pings:
        trip_id = ping["trip_id"] if ping["trip_status"] == "assigned" else None
        if trip_id is not None:
            point = geojson_point(ping.get("geom"))
            trip_points.setdefault(trip_id, []).append((ping, point))

    for trip_id, points in trip_points.items():
        segment: list[list[float]] = []
        color = trip_colors[trip_id]
        for _, point in points + [(None, None)]:
            if point is None:
                if len(segment) > 1:
                    folium.PolyLine(
                        segment,
                        color=color,
                        weight=4,
                        tooltip=f"Trip {trip_id}",
                    ).add_to(map_view)
                segment = []
            else:
                segment.append(point)

    for ping, point in map_points:
        status = ping["trip_status"]
        if status == "assigned":
            color = trip_colors[ping["trip_id"]]
            association = f"Trip {ping['trip_id']}"
        elif status == "ambiguous":
            color = "#ea580c"
            association = "Ambiguous trip match"
        else:
            color = "#6b7280"
            association = "Unassigned"
        folium.CircleMarker(
            point,
            radius=5,
            color=color,
            fill=True,
            fill_opacity=0.85,
            tooltip=f"Ping {ping['ping_id']} · {ping['ts']} · {association}",
        ).add_to(map_view)

    if len({tuple(point) for _, point in map_points}) > 1:
        map_view.fit_bounds([point for _, point in map_points])
    st_folium(
        map_view,
        height=550,
        use_container_width=True,
        returned_objects=[],
        key="breadcrumb_map",
    )
