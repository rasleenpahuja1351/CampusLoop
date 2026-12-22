"""Hostel delivery zones: DBSCAN on hostel coordinates with haversine distance.

eps = 400 m, min_samples = 2. Lone hostels become their own zone. The pickup
point is the zone's medoid hostel gate. Polygons are convex hulls padded by
~60 m so they look sensible on a Leaflet map.
"""
from __future__ import annotations

import json
import math

import numpy as np
from sklearn.cluster import DBSCAN

EARTH_R_M = 6_371_000


def haversine_m(a, b) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    d = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_R_M * math.asin(math.sqrt(d))


def _hull(points):
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _polygon(latlngs, pad_m=60):
    """Pad each point into a small octagon, then hull -> GeoJSON polygon ([lng, lat])."""
    pts = []
    for lat, lng in latlngs:
        dlat = pad_m / 111_320
        dlng = pad_m / (111_320 * math.cos(math.radians(lat)))
        for k in range(8):
            a = 2 * math.pi * k / 8
            pts.append((round(lng + dlng * math.cos(a), 6), round(lat + dlat * math.sin(a), 6)))
    ring = _hull(pts)
    ring.append(ring[0])
    return {"type": "Polygon", "coordinates": [[list(p) for p in ring]]}


def build_zones(hostels: list[dict], eps_m: float = 400, min_samples: int = 2) -> dict:
    """hostels: [{id, name, lat, lng}] -> {"zones": [...], "hostel_zone": {hostel_id: zone_id}}"""
    if not hostels:
        return {"zones": [], "hostel_zone": {}}
    X = np.radians([[h["lat"], h["lng"]] for h in hostels])
    labels = DBSCAN(eps=eps_m / EARTH_R_M, min_samples=min_samples, metric="haversine", algorithm="ball_tree").fit(X).labels_
    nxt = labels.max() + 1
    labels = labels.copy()
    for i, l in enumerate(labels):
        if l == -1:  # lone hostel -> its own zone
            labels[i] = nxt
            nxt += 1
    zones, hz = [], {}
    for zi, lab in enumerate(sorted(set(labels), key=lambda l: min(i for i, x in enumerate(labels) if x == l))):
        members = [h for h, l in zip(hostels, labels) if l == lab]
        # medoid = member minimising total distance to the others
        medoid = min(members, key=lambda m: sum(haversine_m((m["lat"], m["lng"]), (o["lat"], o["lng"])) for o in members))
        zid = f"z{zi + 1}"
        zones.append({
            "id": zid, "name": f"Zone {medoid['name'].split()[-1]}", "hostel_ids": [h["id"] for h in members],
            "pickup_point": {"hostel_id": medoid["id"], "label": f"{medoid['name']} gate",
                             "lat": medoid["lat"], "lng": medoid["lng"]},
            "polygon": _polygon([(h["lat"], h["lng"]) for h in members]),
        })
        for h in members:
            hz[h["id"]] = zid
    return {"zones": zones, "hostel_zone": hz, "params": {"eps_m": eps_m, "min_samples": min_samples}}


if __name__ == "__main__":
    import pandas as pd
    from ml.paths import ARTIFACTS, DATA
    hs = pd.read_csv(DATA / "hostels.csv").to_dict("records")
    z = build_zones(hs)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "zones.json").write_text(json.dumps(z, indent=2))
    for zone in z["zones"]:
        print(zone["id"], zone["name"], zone["hostel_ids"], zone["pickup_point"]["label"])
