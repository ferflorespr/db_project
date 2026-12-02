from concurrent.futures import ThreadPoolExecutor

import requests

PAGE_SIZE = 20


def road_page(base_url, bbox, page, headers):
    """Return full road records and the total matching count."""
    url = f"{base_url.rstrip('/')}/api/v1/road-segments"
    params = {"limit": PAGE_SIZE, "offset": page * PAGE_SIZE}
    if not bbox:
        response = requests.get(f"{url}/geojson", params=params, headers=headers, timeout=30)
        response.raise_for_status()
        data = response.json()
        records = [
            {**feature["properties"], "geom": feature["geometry"]}
            for feature in data["features"]
        ]
        return records, data["count"]

    # Phase II applies its bbox predicate on the list route.
    response = requests.get(url, params={**params, "bbox": bbox}, headers=headers, timeout=30)
    response.raise_for_status()
    data = response.json()

    def by_id(summary):
        road_id = summary["road_id"]
        detail = requests.get(f"{url}/{road_id}", headers=headers, timeout=30)
        detail.raise_for_status()
        record = detail.json()
        if record["road_id"] != road_id:
            raise ValueError(f"Unexpected record for road {road_id}.")
        return record

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(by_id, data["items"])), data["count"]
