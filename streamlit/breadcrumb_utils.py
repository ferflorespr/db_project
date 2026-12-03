from __future__ import annotations

import re
from datetime import datetime, timezone
from math import isfinite
from typing import Any, Callable

import requests


_RFC3339 = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}"
    r"(?:\.\d{1,6})?(?:[Zz]|[+-]\d{2}:\d{2})$"
)


def parse_rfc3339_utc(value: str, field_name: str) -> tuple[datetime, str]:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a timestamp string.")
    text = value.strip()
    if not _RFC3339.fullmatch(text):
        raise ValueError(
            f"{field_name} must be RFC 3339 and include a timezone, "
            "for example 2026-12-02T08:30:00-04:00."
        )
    normalized = text[:-1] + "+00:00" if text[-1:] in ("Z", "z") else text
    try:
        parsed = datetime.fromisoformat(normalized).astimezone(timezone.utc)
    except ValueError as exc:
        raise ValueError(f"{field_name} is not a valid date and time.") from exc
    return parsed, parsed.isoformat(timespec="auto").replace("+00:00", "Z")


def parse_interval(
    start_text: str, end_text: str
) -> tuple[datetime, datetime, str, str]:
    start, from_ts = parse_rfc3339_utc(start_text, "Start timestamp")
    end, to_ts = parse_rfc3339_utc(end_text, "End timestamp")
    if end < start:
        raise ValueError("End timestamp must be the same as or later than start timestamp.")
    return start, end, from_ts, to_ts


def geojson_point(value: Any) -> list[float] | None:
    if not isinstance(value, dict) or value.get("type") != "Point":
        return None
    coordinates = value.get("coordinates")
    if (
        not isinstance(coordinates, list)
        or len(coordinates) < 2
        or any(type(coordinate) not in (int, float) for coordinate in coordinates[:2])
    ):
        return None
    longitude, latitude = coordinates[:2]
    if (
        not isfinite(longitude)
        or not isfinite(latitude)
        or not -180 <= longitude <= 180
        or not -90 <= latitude <= 90
    ):
        return None
    return [latitude, longitude]


def fetch_all_pages(
    url: str,
    headers: dict[str, str],
    params: dict[str, Any],
    *,
    id_field: str,
    expected_vehicle_id: int,
    page_size: int = 100,
    get: Callable[..., Any] = requests.get,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen_ids: set[Any] = set()
    offset = 0
    total: int | None = None

    while total is None or offset < total:
        response = get(
            url,
            headers=headers,
            params={**params, "limit": page_size, "offset": offset},
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise ValueError("The API returned an invalid paginated response.")
        if type(payload.get("count")) is not int or payload["count"] < 0:
            raise ValueError("The API returned an invalid result count.")
        if (
            type(payload.get("vehicle_id")) is not int
            or payload["vehicle_id"] != expected_vehicle_id
        ):
            raise ValueError("The API response did not match the requested vehicle.")

        if total is None:
            total = payload["count"]
        elif payload["count"] != total:
            raise ValueError("The result count changed while pages were being retrieved.")

        page = payload["items"]
        if len(page) > page_size or offset + len(page) > total:
            raise ValueError("The API returned inconsistent pagination data.")
        if not page and offset < total:
            raise ValueError("The API returned an incomplete page of results.")

        for item in page:
            if (
                not isinstance(item, dict)
                or type(item.get(id_field)) is not int
                or item[id_field] <= 0
            ):
                raise ValueError("The API returned a result without its required identifier.")
            item_id = item[id_field]
            if item_id in seen_ids:
                raise ValueError("The API returned a duplicate result during pagination.")
            seen_ids.add(item_id)
        items.extend(page)
        offset += len(page)

    if len(items) != total:
        raise ValueError("The API returned fewer results than its reported count.")
    return items


def associate_pings(
    pings: list[dict[str, Any]], trips: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    valid_trips = []
    for trip in trips:
        start_value = trip.get("start_ts")
        end_value = trip.get("end_ts")
        if start_value is None or end_value is None:
            continue
        start, _ = parse_rfc3339_utc(start_value, "trip start_ts")
        end, _ = parse_rfc3339_utc(end_value, "trip end_ts")
        if end < start:
            raise ValueError(f"Trip {trip.get('trip_id')} has an invalid time range.")
        valid_trips.append((trip, start, end))

    associated: list[dict[str, Any]] = []
    for ping in pings:
        ping_time, _ = parse_rfc3339_utc(ping.get("ts", ""), "ping timestamp")
        matching_ids = [
            trip["trip_id"]
            for trip, start, end in valid_trips
            if start <= ping_time <= end
        ]
        result = dict(ping)
        result["associated_trip_ids"] = matching_ids
        if len(matching_ids) == 1:
            result["trip_status"] = "assigned"
            result["trip_id"] = matching_ids[0]
        elif matching_ids:
            result["trip_status"] = "ambiguous"
            result["trip_id"] = None
        else:
            result["trip_status"] = "unassigned"
            result["trip_id"] = None
        associated.append((ping_time, result))

    associated.sort(key=lambda item: (item[0], item[1]["ping_id"]))
    return [result for _, result in associated]
