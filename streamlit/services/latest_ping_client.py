"""CT3-09: reuse the Phase II REST API; never query the database directly."""
from math import isfinite
import requests


def fetch_latest_pings(base_url, headers, bbox=''):
    base = base_url.rstrip('/')
    if not base.endswith('/api/v1'):
        base += '/api/v1'

    bounds = None
    if bbox:
        west, south, east, north = map(float, bbox.split(','))
        if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
            raise ValueError('Invalid bounding box.')
        bounds = west, south, east, north

    with requests.Session() as session:
        def get(path, **params):
            response = session.get(f'{base}{path}', headers=headers,
                                   params=params, timeout=(5, 30))
            response.raise_for_status()
            return response.json()

        # The vehicle list is paginated; exhaust it before querying pings.
        vehicles = []
        seen = set()
        offset = 0
        total = None
        while True:
            page = get('/vehicles', limit=100, offset=offset)
            items = page['items']
            count = page['count']
            if total is None:
                total = count
            if count != total:
                raise ValueError('Fleet changed during retrieval; retry.')
            for vehicle in items:
                vid = vehicle['vehicle_id']
                if vid in seen:
                    raise ValueError('Duplicate vehicle in paginated response.')
                seen.add(vid)
                vehicles.append(vehicle)
            offset += len(items)
            if offset == total:
                break
            if not items or offset > total:
                raise ValueError('Incomplete fleet response.')

        records = []
        for vehicle in vehicles:
            vid = vehicle['vehicle_id']
            path = f'/vehicles/{vid}/pings'
            # Existing endpoint orders ts ASC, ping_id ASC. Its final row
            # is therefore the newest timestamp, with highest ID on ties.
            for attempt in range(3):
                first = get(path, limit=1, offset=0)
                count = first['count']
                if count == 0:
                    if first['items']:
                        raise ValueError(f'Inconsistent ping count for vehicle {vid}.')
                    ping = None
                    break
                last = first if count == 1 else get(path, limit=1, offset=count - 1)
                if last['count'] == count and len(last['items']) == 1:
                    ping = last['items'][0]
                    break
            else:
                raise ValueError(f'Ping history changed for vehicle {vid}; retry.')
            if ping is None:
                continue

            # Filter ONLY after identifying the latest exact ping row.
            geom = ping['geom']
            if not isinstance(geom, dict) or geom.get('type') != 'Point':
                raise ValueError(f'Invalid geometry for ping {ping["ping_id"]}.')
            lon, lat = map(float, geom['coordinates'][:2])
            if not (isfinite(lon) and isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
                raise ValueError(f'Invalid coordinates for ping {ping["ping_id"]}.')
            if bounds:
                west, south, east, north = bounds
                if not (west <= lon <= east and south <= lat <= north):
                    continue
            records.append({
                'vehicle_id': vid,
                'plate_number': vehicle['plate_number'],
                'ping_id': ping['ping_id'],
                'ts': ping['ts'],
                'speed_kph': ping['speed_kph'],
                'geom': geom,
            })
        return records
