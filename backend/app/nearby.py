"""Nearby hospitals / clinics / doctors from OpenStreetMap (Overpass + Nominatim; free, no API key).

Privacy: the browser asks the patient for permission before sharing GPS, coordinates are rounded to ~100 m before
they leave this server, nothing is stored, and no name or account detail is sent to OpenStreetMap."""
import json
import math
import re
import time
import urllib.parse
import urllib.request
from collections import defaultdict, deque

from fastapi import HTTPException

UA = "MedLucid/1.0 (student project; nearby-care)"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
NOMINATIM = "https://nominatim.openstreetmap.org/search"
# Only thalassemia / blood-disorder care is shown. OpenStreetMap rarely tags a speciality, so this matches on the
# name, speciality and description text; a hematologist whose listing says none of these will not appear.
RELEVANT = re.compile(r"thalass|h?aemato|hemato|sickle|blood\s*disorder|\bbmt\b|bone\s*marrow", re.I)
KINDS = {"hospital": "Hospital", "clinic": "Clinic", "doctors": "Doctor"}
_cache: dict = {}
_sent: dict[int, deque] = defaultdict(deque)
CACHE_SECONDS = 600


def _limit(user_id: int, per_10min: int = 20):
    now, q = time.time(), _sent[user_id]
    while q and now - q[0] > 600:
        q.popleft()
    if len(q) >= per_10min:
        raise HTTPException(status_code=429, detail="Too many searches. Please wait a few minutes.")
    q.append(now)


def _distance_km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = 0.5 - math.cos((lat2 - lat1) * p) / 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2
    return 12742 * math.asin(math.sqrt(a))


def _get_json(req, timeout=30):
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def _address(tags):
    if tags.get("addr:full"):
        return tags["addr:full"]
    parts = [tags.get(k) for k in ("addr:housenumber", "addr:street", "addr:suburb", "addr:city", "addr:postcode")]
    return ", ".join(p for p in parts if p) or None


def parse(elements, lat, lon):
    """Overpass elements -> list of places sorted by distance (unnamed entries are dropped as not useful)."""
    out, seen = [], set()
    for el in elements:
        tags = el.get("tags", {})
        name = tags.get("name")
        el_lat = el.get("lat") or (el.get("center") or {}).get("lat")
        el_lon = el.get("lon") or (el.get("center") or {}).get("lon")
        if not name or el_lat is None or el_lon is None:
            continue
        if not RELEVANT.search(" ".join(str(tags.get(k) or "") for k in ("name", "healthcare:speciality", "description", "speciality"))):
            continue
        key = (name.lower(), round(el_lat, 3), round(el_lon, 3))
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "name": name,
            "kind": KINDS.get(tags.get("amenity"), "Clinic"),
            "speciality": (tags.get("healthcare:speciality") or tags.get("description") or "").replace(";", ", ") or None,
            "address": _address(tags),
            "phone": tags.get("phone") or tags.get("contact:phone"),
            "opening_hours": tags.get("opening_hours"),
            "distance_km": round(_distance_km(lat, lon, el_lat, el_lon), 1),
            "lat": el_lat, "lon": el_lon,
        })
    return sorted(out, key=lambda p: p["distance_km"])[:25]


def search(user_id: int, lat: float, lon: float, radius_km: float):
    _limit(user_id)
    lat, lon = round(lat, 3), round(lon, 3)            # ~100 m precision is plenty and avoids exposing an exact spot
    key = (lat, lon, radius_km)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    query = f'[out:json][timeout:15];(nw["healthcare:speciality"~"haemat|hemat|thalass",i](around:{int(radius_km * 1000)},{lat},{lon});nw["amenity"~"^(hospital|clinic|doctors)$"]["name"~"thalass|haemat|hemat|sickle",i](around:{int(radius_km * 1000)},{lat},{lon}););out center 60;'
    body = urllib.parse.urlencode({"data": query}).encode()
    last = None
    for url in OVERPASS:
        try:
            data = _get_json(urllib.request.Request(url, data=body, headers={"User-Agent": UA}), timeout=12)
            places = parse(data.get("elements", []), lat, lon)
            _cache[key] = (time.time(), places)
            return places
        except Exception as exc:                          # try the next mirror
            last = exc
    # Overpass is a free public service and is often at capacity; Nominatim (same OpenStreetMap data) is the fallback.
    try:
        places = _nominatim_places(lat, lon, radius_km)
        _cache[key] = (time.time(), places)
        return places
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The map service is busy right now. Please try again in a minute.") from (exc or last)


def _nominatim_places(lat, lon, radius_km):
    dlat = radius_km / 111.0
    dlon = radius_km / (111.0 * max(0.2, math.cos(math.radians(lat))))
    box = f"{lon - dlon},{lat + dlat},{lon + dlon},{lat - dlat}"          # left,top,right,bottom
    elements = []
    for i, term in enumerate(("thalassemia", "hematologist", "haematology")):
        if i:
            time.sleep(1.1)                                              # Nominatim's usage policy: at most 1 request/second
        url = NOMINATIM + "?" + urllib.parse.urlencode({"q": term, "format": "jsonv2", "limit": 40, "bounded": 1, "viewbox": box,
                                                          "extratags": 1, "namedetails": 0, "countrycodes": "in"})
        for row in _get_json(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=20):
            extra = row.get("extratags") or {}
            amenity = row.get("type") if row.get("type") in KINDS else "clinic"
            elements.append({"lat": float(row["lat"]), "lon": float(row["lon"]), "tags": {
                "amenity": amenity, "name": row.get("name") or None,
                "addr:full": ", ".join(row.get("display_name", "").split(", ")[1:4]) or None,
                "phone": extra.get("phone") or extra.get("contact:phone"), "opening_hours": extra.get("opening_hours"),
                "description": extra.get("healthcare:speciality")}})
    return parse(elements, lat, lon)


def geocode(user_id: int, text: str):
    _limit(user_id)
    url = NOMINATIM + "?" + urllib.parse.urlencode({"q": text, "format": "json", "limit": 1, "countrycodes": "in"})
    try:
        rows = _get_json(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=15)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Could not look up that place right now.") from exc
    if not rows:
        raise HTTPException(status_code=404, detail="Couldn't find that place. Try a city name or PIN code.")
    return {"lat": float(rows[0]["lat"]), "lon": float(rows[0]["lon"]), "label": rows[0].get("display_name", text)[:120]}
