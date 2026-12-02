#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0
# AI-generated (Claude)
"""Fetch dive sites from OpenStreetMap and write them as one GeoJSON file.

The output is a FeatureCollection with one feature per line, sorted by id,
so that a change to one site changes one line in git. Only the Python
standard library is used, so the CI job has nothing to install.

Usage:
    python scripts/update.py --out path/to/sites.geojson
    python scripts/update.py --out sites.geojson --input saved-overpass.json
"""

import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

# Everything that might be a dive site. The narrower rules are applied in
# Python by is_dive_site(), where they are easier to read and test.
QUERY = """[out:json][timeout:180];
(
  nwr["scuba_diving:divespot"];
  nwr["sport"~"(^|;)scuba_diving(;|$)"];
);
out tags center meta;
"""

# A run that loses more sites than this is treated as a fault, not news.
MAX_DROP_FRACTION = 0.05
MAX_DROP_COUNT = 200

TYPE_ORDER = {"node": 0, "way": 1, "relation": 2}
BUSINESS_AMENITIES = {"dive_centre", "dive_center"}


def user_agent():
    """Identify the job to Overpass, pointing at the repository if known."""
    repo = os.environ.get("GITHUB_REPOSITORY", "osm-dive-data")
    return f"osm-dive-data (https://github.com/{repo})"


def fetch_overpass(query, endpoints=OVERPASS_ENDPOINTS, attempts_per_endpoint=2):
    """Run an Overpass query, trying each endpoint in turn. Returns parsed JSON."""
    body = urllib.parse.urlencode({"data": query}).encode()
    last_error = None
    for endpoint in endpoints:
        for attempt in range(attempts_per_endpoint):
            try:
                req = urllib.request.Request(endpoint, data=body, headers={"User-Agent": user_agent()})
                with urllib.request.urlopen(req, timeout=240) as resp:
                    return json.load(resp)
            except Exception as exc:  # network errors, timeouts, bad JSON
                last_error = exc
                print(f"Overpass {endpoint} attempt {attempt + 1} failed: {exc}", file=sys.stderr)
                time.sleep(30)
    raise RuntimeError(f"All Overpass endpoints failed: {last_error}")


def sport_values(tags):
    """Split a semicolon-separated sport tag into a set of values."""
    return {v.strip() for v in tags.get("sport", "").split(";") if v.strip()}


def is_dive_site(tags):
    """Decide whether an OSM element belongs in the list.

    Anything with a dive spot tag is kept, even if it is also a business,
    because places like indoor dive centres are real dive sites. Otherwise,
    elements whose sport includes scuba_diving are kept unless they are
    a shop, a club, or a dive centre.
    """
    divespot = tags.get("scuba_diving:divespot")
    if divespot is not None:
        return divespot != "no"
    if "scuba_diving" not in sport_values(tags):
        return False
    if tags.get("amenity") in BUSINESS_AMENITIES or "shop" in tags or "club" in tags:
        return False
    return True


def position(element):
    """Return (lon, lat) for a node, or the centre of a way or relation."""
    if element["type"] == "node":
        lat, lon = element.get("lat"), element.get("lon")
    else:
        centre = element.get("center") or {}
        lat, lon = centre.get("lat"), centre.get("lon")
    if lat is None or lon is None:
        return None
    return (round(float(lon), 7), round(float(lat), 7))


def to_feature(element):
    """Convert one Overpass element to a GeoJSON feature, or None if unusable."""
    pos = position(element)
    if pos is None:
        return None
    tags = element.get("tags", {})
    props = {"tags": dict(sorted(tags.items()))}
    if "version" in element:
        props["version"] = element["version"]
    if "timestamp" in element:
        props["timestamp"] = element["timestamp"]
    return {
        "type": "Feature",
        "id": f"{element['type']}/{element['id']}",
        "geometry": {"type": "Point", "coordinates": list(pos)},
        "properties": props,
    }


def sort_key(feature):
    """Sort by element type, then numeric id, so output order never changes."""
    kind, num = feature["id"].split("/")
    return (TYPE_ORDER.get(kind, 9), int(num))


def build_features(overpass):
    """Filter and convert an Overpass response into sorted features."""
    features = []
    for element in overpass.get("elements", []):
        if element.get("type") not in TYPE_ORDER:
            continue
        if not is_dive_site(element.get("tags", {})):
            continue
        feature = to_feature(element)
        if feature is not None:
            features.append(feature)
    features.sort(key=sort_key)
    return features


def validate(features):
    """Raise ValueError if the features are malformed."""
    if not features:
        raise ValueError("No dive sites in the result")
    seen = set()
    for f in features:
        if f["id"] in seen:
            raise ValueError(f"Duplicate id {f['id']}")
        seen.add(f["id"])
        lon, lat = f["geometry"]["coordinates"]
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError(f"Position out of range for {f['id']}: {lon}, {lat}")


def normalise(feature):
    """Rebuild a feature read from disk in the same key order as to_feature()."""
    props = feature.get("properties", {})
    out_props = {"tags": dict(sorted(props.get("tags", {}).items()))}
    for key in ("version", "timestamp"):
        if key in props:
            out_props[key] = props[key]
    return {"type": "Feature", "id": feature["id"],
            "geometry": {"type": "Point", "coordinates": feature["geometry"]["coordinates"]},
            "properties": out_props}


def feature_line(feature):
    """Serialise one feature on a single line with stable formatting."""
    # Key order is fixed by to_feature(), and tags are sorted there, so the
    # line reads naturally (type, id, geometry, properties) and never shifts.
    return json.dumps(feature, ensure_ascii=False, separators=(",", ":"))


def render(features, osm_base):
    """Render the whole file: a header line, one feature per line, a footer."""
    header = {
        "type": "FeatureCollection",
        "attribution": "© OpenStreetMap contributors",
        "license": "ODbL-1.0",
        "license_url": "https://opendatacommons.org/licenses/odbl/1-0/",
        "osm_base": osm_base,
        "count": len(features),
    }
    head = json.dumps(header, ensure_ascii=False, separators=(",", ":"))
    # Open the features array on the header line, so each feature owns a line.
    lines = [head[:-1] + ',"features":[']
    body = [feature_line(f) for f in features]
    lines += [line + "," for line in body[:-1]] + body[-1:]
    lines.append("]}")
    return "\n".join(lines) + "\n"


def read_existing(path):
    """Return the feature lines of an existing output file, or None."""
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return [feature_line(normalise(f)) for f in data.get("features", [])]


def check_drop(old_count, new_count):
    """Raise RuntimeError if the site count fell further than the safety limits."""
    if old_count is None:
        return
    drop = old_count - new_count
    if drop > MAX_DROP_COUNT or drop > old_count * MAX_DROP_FRACTION:
        raise RuntimeError(
            f"Site count fell from {old_count} to {new_count}; refusing to write. "
            "Run with --force if this is a real change."
        )


def main(argv=None):
    """Fetch, filter, check, and write the dive site file. Returns an exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, help="output GeoJSON path")
    parser.add_argument("--input", help="use a saved Overpass JSON response instead of querying")
    parser.add_argument("--force", action="store_true", help="skip the safety check on dropped sites")
    args = parser.parse_args(argv)

    if args.input:
        with open(args.input, encoding="utf-8") as fh:
            overpass = json.load(fh)
    else:
        overpass = fetch_overpass(QUERY)

    features = build_features(overpass)
    validate(features)

    old_lines = read_existing(args.out)
    new_lines = [feature_line(f) for f in features]
    if old_lines == new_lines:
        print(f"No change: {len(features)} sites")
        return 0
    if not args.force:
        check_drop(len(old_lines) if old_lines is not None else None, len(new_lines))

    osm_base = overpass.get("osm3s", {}).get("timestamp_osm_base", "")
    text = render(features, osm_base)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)

    if old_lines is None:
        print(f"Wrote {len(features)} sites")
    else:
        old_set, new_set = set(old_lines), set(new_lines)
        old_ids = {json.loads(l)["id"] for l in old_lines}
        new_ids = {f["id"] for f in features}
        added, removed = len(new_ids - old_ids), len(old_ids - new_ids)
        changed = len(new_set - old_set) - added
        print(f"Updated: {len(features)} sites, +{added} -{removed} ~{changed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
