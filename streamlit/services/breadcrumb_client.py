"""CT3-10: vehicle breadcrumbs using only the existing REST API."""
from datetime import datetime, timezone
from math import isfinite
import requests


def parse_timestamp(value):
    try:
        text = str(value).strip()
        if 'T' not in text and ' ' not in text:
            raise ValueError
        dt = datetime.fromisoformat(text.replace('Z', '+00:00'))
        if dt.tzinfo is None or dt.microsecond:
            raise ValueError
        return dt.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError('Enter ISO 8601 timestamps with timezone and whole seconds, e.g. 2026-02-22T12:00:00Z.') from exc


def utc_text(dt):
    return dt.isoformat(timespec='seconds').replace('+00:00', 'Z')


def get_pages(session, url, headers, vehicle_id, id_field, filters=None, limit=100):
    rows, seen = [], set()
    expected = None
    while True:
        response = session.get(url, headers=headers, params={**(filters or {}), 'limit': limit, 'offset': len(rows)}, timeout=(5, 30))
        if response.status_code == 404:
            raise ValueError(f'Vehicle {vehicle_id} does not exist.')
        response.raise_for_status()
        data = response.json()
        if data['vehicle_id'] != vehicle_id or data['offset'] != len(rows):
            raise ValueError('Unexpected vehicle or page offset in API response.')
        count, items = data['count'], data['items']
        if expected is None:
            expected = count
        if count != expected:
            raise ValueError('API results changed during pagination. Submit again.')
        for item in items:
            if item[id_field] in seen or item.get('vehicle_id', vehicle_id) != vehicle_id:
                raise ValueError('Duplicate ID or mismatched vehicle in API response.')
            seen.add(item[id_field])
            rows.append(item)
        if len(rows) == expected:
            return rows
        if not items or len(rows) > expected:
            raise ValueError('Incomplete paginated API response.')


def annotate_pings(pings, trips, vehicle_id, start, end):
    intervals = []
    for trip in trips:
        if trip.get('vehicle_id', vehicle_id) != vehicle_id:
            raise ValueError('Trip belongs to a different vehicle.')
        if trip.get('start_ts') is None or trip.get('end_ts') is None:
            continue
        a, b = parse_timestamp(trip['start_ts']), parse_timestamp(trip['end_ts'])
        if a <= b and a <= end and b >= start:
            intervals.append((a, b, trip['trip_id']))
    rows = []
    for ping in pings:
        if ping.get('vehicle_id', vehicle_id) != vehicle_id:
            raise ValueError('Ping belongs to a different vehicle.')
        ts = parse_timestamp(ping['ts'])
        if not start <= ts <= end:
            raise ValueError('API returned a ping outside the requested interval.')
        geom = ping.get('geom')
        if not isinstance(geom, dict) or geom.get('type') != 'Point':
            raise ValueError(f'Ping {ping["ping_id"]} has missing or invalid Point geometry.')
        try:
            lon, lat = map(float, geom['coordinates'][:2])
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise ValueError(f'Invalid coordinates for ping {ping["ping_id"]}.') from exc
        if not (isfinite(lon) and isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError(f'Invalid coordinates for ping {ping["ping_id"]}.')
        ids = sorted({tid for a, b, tid in intervals if a <= ts <= b})
        rows.append({**ping, 'vehicle_id': vehicle_id, 'trip_ids': ids,
                     'trip_id': ids[0] if len(ids) == 1 else None,
                     'trip_association': 'Time match' if len(ids) == 1 else ('Ambiguous overlap' if ids else 'No matching trip'),
                     'lat': lat, 'lon': lon})
    return sorted(rows, key=lambda r: (parse_timestamp(r['ts']), r['ping_id']))


def trail_runs(rows):
    """Only connect consecutive pings uniquely associated with the same trip."""
    runs = []
    for row in rows:
        tid = row['trip_id']
        if tid is not None and runs and runs[-1][-1]['trip_id'] == tid:
            runs[-1].append(row)
        else:
            runs.append([row])
    return runs


def fetch_breadcrumb(base_url, headers, vehicle_id, start_text, end_text):
    try:
        vehicle_id = int(str(vehicle_id).strip())
        if vehicle_id <= 0:
            raise ValueError
    except ValueError as exc:
        raise ValueError('Vehicle ID must be a positive integer.') from exc
    start, end = parse_timestamp(start_text), parse_timestamp(end_text)
    if end < start:
        raise ValueError('End timestamp must be at or after start timestamp.')
    base = base_url.rstrip('/')
    if not base.endswith('/api/v1'):
        base += '/api/v1'
    path = f'{base}/vehicles/{vehicle_id}'
    with requests.Session() as session:
        pings = get_pages(session, path + '/pings', headers, vehicle_id, 'ping_id',
                          {'from_ts': utc_text(start), 'to_ts': utc_text(end)})
        # The trips endpoint uses full containment, not overlap. Fetch all trips.
        trips = get_pages(session, path + '/trips', headers, vehicle_id, 'trip_id') if pings else []
    return {'vehicle_id': vehicle_id, 'from_ts': utc_text(start), 'to_ts': utc_text(end),
            'rows': annotate_pings(pings, trips, vehicle_id, start, end)}
