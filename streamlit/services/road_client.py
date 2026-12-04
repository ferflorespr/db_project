"""Road segment REST client. No database access from the frontend."""
from math import isfinite

import requests

PAGE_SIZE = 1000
REQUEST_TIMEOUT = 30


def _endpoint(base_url):
    base = base_url.rstrip('/')
    if not base.endswith('/api/v1'):
        base += '/api/v1'
    return f'{base}/road-segments'


def normalize_bbox(value):
    if not value.strip():
        return None
    try:
        west, south, east, north = map(float, value.split(','))
    except ValueError:
        raise ValueError('Enter four numbers: west, south, east, north.') from None
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError('Use valid coordinates with west < east and south < north.')
    return ','.join(map(str, (west, south, east, north)))



def bbox_from_drawing(feature):
    """Convert a Leaflet rectangle (GeoJSON lon/lat polygon) to the API bbox."""
    if not isinstance(feature, dict):
        return None
    geometry = feature.get('geometry') or {}
    if geometry.get('type') != 'Polygon':
        return None
    try:
        ring = geometry['coordinates'][0]
        points = [(float(point[0]), float(point[1])) for point in ring]
        if len(points) < 4 or not all(isfinite(n) for point in points for n in point):
            raise ValueError
        west = min(point[0] for point in points)
        east = max(point[0] for point in points)
        south = min(point[1] for point in points)
        north = max(point[1] for point in points)
    except (ValueError, TypeError, KeyError, IndexError, OverflowError):
        raise ValueError('The drawn bounding box has invalid coordinates.') from None
    return normalize_bbox(f'{west},{south},{east},{north}')


def _pages(session, url, headers, collection, *, bbox=None):
    """Read every page, rejecting inconsistent counts and premature endings."""
    offset = 0
    total = None
    while True:
        params = {'limit': PAGE_SIZE, 'offset': offset}
        if bbox is not None:
            params['bbox'] = bbox
        response = session.get(url, params=params, headers=headers, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        payload = response.json()
        if collection == 'features' and payload.get('type') != 'FeatureCollection':
            raise ValueError('The API did not return a GeoJSON FeatureCollection.')
        batch, count = payload[collection], payload['count']
        if type(count) is not int or count < 0 or not isinstance(batch, list):
            raise ValueError('Invalid pagination response from the road API.')
        if total is None:
            total = count
        if count != total or offset + len(batch) > total:
            raise ValueError('Road records changed during retrieval. Refresh and retry.')
        yield from batch
        offset += len(batch)
        if offset == total:
            return
        if not batch:
            raise ValueError('The API stopped before returning all road records.')


def _record(feature):
    if feature.get('type') != 'Feature':
        raise ValueError('Invalid road GeoJSON feature.')
    record = dict(feature['properties'])
    road_id = record['road_id']
    geometry = feature['geometry']
    if not isinstance(geometry, dict) or geometry.get('type') != 'LineString':
        raise ValueError(f'Road {road_id} has no usable LineString.')
    coordinates = geometry.get('coordinates')
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        raise ValueError(f'Road {road_id} has incomplete geometry.')
    for point in coordinates:
        if (not isinstance(point, (list, tuple)) or len(point) < 2
                or any(type(n) not in (float, int) or not isfinite(n) for n in point[:2])
                or not (-180 <= point[0] <= 180 and -90 <= point[1] <= 90)):
            raise ValueError(f'Road {road_id} has invalid coordinates.')
    return {**record, 'geom': geometry}


def fetch_roads(base_url, bbox, headers):
    """Use Phase II's bbox list route, then join with bulk GeoJSON by road_id.

    The existing GeoJSON route explicitly rejects bbox. Keep that API contract
    and avoid one HTTP request per road. Both map and table use the returned list.
    """
    url = _endpoint(base_url)
    bbox = normalize_bbox(bbox or '')
    with requests.Session() as session:
        wanted = None
        if bbox is not None:
            wanted = set()
            for item in _pages(session, url, headers, 'items', bbox=bbox):
                road_id = item['road_id']
                if road_id in wanted:
                    raise ValueError('Duplicate road ID in filtered API results.')
                wanted.add(road_id)
            if not wanted:
                return []

        records = []
        seen = set()
        for feature in _pages(session, f'{url}/geojson', headers, 'features'):
            road_id = feature['properties']['road_id']
            if road_id in seen:
                raise ValueError('Duplicate road ID in GeoJSON API results.')
            seen.add(road_id)
            if wanted is None or road_id in wanted:
                records.append(_record(feature))
        if wanted is not None and not wanted.issubset(seen):
            raise ValueError('Some filtered roads have no GeoJSON record. Refresh and retry.')
        return sorted(records, key=lambda road: road['road_id'])
