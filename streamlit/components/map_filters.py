def validate_bbox(value):

    if not value.strip():
        return None

    coordinates = [
        float(x.strip())
        for x in value.split(",")
    ]

    if len(coordinates) != 4:
        raise ValueError("Enter exactly four coordinates.")

    min_lon, min_lat, max_lon, max_lat = coordinates

    if not (
        -180 <= min_lon < max_lon <= 180
        and -90 <= min_lat < max_lat <= 90
    ):
        raise ValueError("Invalid coordinate ranges.")

    return ",".join(map(str, coordinates))
