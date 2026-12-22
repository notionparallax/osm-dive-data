#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0
# AI-generated (Claude)
"""List the candidate dive sites that OpenStreetMap does not have yet.

Reads the OpenStreetMap extract (sites.geojson) and a list of candidate
sites from another source, such as dive-sites.net, and writes the
candidates with no matching OpenStreetMap site as GeoJSON, one feature per
line, sorted by id. OSM-divespot shows them as sites still to map. The
file is worked out again from scratch on every run, so a candidate drops
off as soon as someone maps it, and comes back if the site is deleted.

A candidate counts as mapped when an OpenStreetMap dive site is very close
to it, or is a little further away and has a similar name.

Usage:
    python scripts/match.py --sites sites.geojson \\
        --candidates candidates/dive-sites.net.json \\
        --skip candidates/skip.txt --out todo.geojson
"""

import argparse
import difflib
import json
import math
import os
import re
import sys
import unicodedata

# Any OpenStreetMap dive site this close counts as a match, whatever its name.
NEAR_M = 250
# Further out than NEAR_M, a site only counts if its name is similar.
NAMED_M = 2000
# The nearest OpenStreetMap site is reported if it is within this distance,
# so a diver can see what is already mapped before adding a new site.
REPORT_M = 2000
# How many of the names divers logged for a site to publish with it.
MAX_ALIASES = 5
# Similarity needed between two names, from difflib, after normalising.
NAME_RATIO = 0.8

SOURCE = "dive-sites.net"
SOURCE_URL = "https://dive-sites.net"

# OpenStreetMap tags that hold a name, other than name:<language>.
NAME_KEYS = ("name", "alt_name", "loc_name", "official_name", "short_name", "old_name")

# Words too common in dive site names to say anything about a match.
STOPWORDS = {
    "the", "and", "of", "de", "la", "le", "el", "der", "die", "das", "dive", "diving",
    "site", "spot", "point", "reef", "wreck", "bay", "beach", "lake", "see", "e", "a",
    "rock", "rocks", "island", "isla", "ile", "house", "wall", "cave", "garden", "canyon",
    "pinnacle", "shoal", "bank", "cove", "harbour", "harbor", "pier", "jetty", "north",
    "south", "east", "west", "big", "little", "small", "great", "blue", "white", "black",
}


def distance_m(lat1, lon1, lat2, lon2):
    """Return the distance in metres between two points (haversine)."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def normalise_name(name):
    """Fold a name for comparison: case, accents, apostrophes and punctuation.

    "Gordon's Bay" and "gordons bay" both become "gordons bay".
    """
    text = unicodedata.normalize("NFKD", name or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.casefold().replace("'", "").replace("\u2019", "")
    text = re.sub(r"[^\w]+", " ", text)
    return " ".join(text.split())


def words(normalised):
    """Return the words of a normalised name that are worth comparing."""
    return {w for w in normalised.split() if w not in STOPWORDS and not w.isdigit()}


def names_similar(a, b, strict=False):
    """Decide whether two normalised names probably mean the same site.

    They match if they are nearly the same string, if one contains the
    other as whole words (so "d hemmoor kreidesee e1" matches "kreidesee"),
    or if they share most of their significant words. With strict, only
    near-identical strings, or the same significant words, count: that is
    used for divers' aliases, which are often just a town or a region.
    """
    if not a or not b:
        return False
    if a == b or difflib.SequenceMatcher(None, a, b).ratio() >= NAME_RATIO:
        return True
    wa, wb = words(a), words(b)
    if strict:
        return bool(wa) and wa == wb
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) >= 4 and words(short) and re.search(r"\b" + re.escape(short) + r"\b", long_):
        return True
    if wa and wb:
        shared = len(wa & wb)
        return shared >= 1 and shared / min(len(wa), len(wb)) >= 0.5 and shared / max(len(wa), len(wb)) > 0.5
    return False


def osm_names(tags):
    """Return every name an OpenStreetMap element carries, normalised."""
    out = set()
    for key, value in tags.items():
        if key in NAME_KEYS or key.startswith("name:"):
            for part in value.split(";"):
                n = normalise_name(part)
                if n:
                    out.add(n)
    return out


class SiteIndex:
    """OpenStreetMap sites in a coarse grid, for finding those near a point."""

    CELL = 0.05  # degrees, about 5 km north to south

    def __init__(self, features):
        """Index the point features of a GeoJSON FeatureCollection."""
        self.cells = {}
        for f in features:
            geometry = f.get("geometry") or {}
            if geometry.get("type") != "Point":
                continue
            lon, lat = geometry["coordinates"][:2]
            tags = (f.get("properties") or {}).get("tags") or {}
            site = {"id": f["id"], "lat": lat, "lon": lon,
                    "name": tags.get("name", ""), "names": osm_names(tags)}
            self.cells.setdefault(self._cell(lat, lon), []).append(site)

    def _cell(self, lat, lon):
        """Return the grid cell holding a point."""
        return (math.floor(lat / self.CELL), math.floor(lon / self.CELL))

    def near(self, lat, lon, radius_m):
        """Return (distance, site) pairs within radius_m, nearest first."""
        span_lat = radius_m / 111000.0
        span_lon = radius_m / (111000.0 * max(math.cos(math.radians(lat)), 0.01))
        lat0, lon0 = self._cell(lat - span_lat, lon - span_lon)
        lat1, lon1 = self._cell(lat + span_lat, lon + span_lon)
        found = []
        for i in range(lat0, lat1 + 1):
            for j in range(lon0, lon1 + 1):
                for site in self.cells.get((i, j), []):
                    d = distance_m(lat, lon, site["lat"], site["lon"])
                    if d <= radius_m:
                        found.append((d, site))
        found.sort(key=lambda pair: (pair[0], pair[1]["id"]))
        return found


def candidate_names(candidate):
    """Return the candidate's main name and its aliases, normalised."""
    names = {normalise_name(candidate.get("name", ""))}
    for alias in candidate.get("aliases") or []:
        names.add(normalise_name(alias))
    names.discard("")
    return names


def match(candidate, index):
    """Return the OpenStreetMap site a candidate matches, or None.

    The result is a (distance, site, reason) tuple, where reason is "near"
    or "name".
    """
    lat, lon = candidate["lat"], candidate["lng"]
    nearby = index.near(lat, lon, max(NEAR_M, NAMED_M))
    if nearby and nearby[0][0] <= NEAR_M:
        return (nearby[0][0], nearby[0][1], "near")
    main = normalise_name(candidate.get("name", ""))
    aliases = candidate_names(candidate) - {main}
    for d, site in nearby:
        for osm_name in site["names"]:
            if names_similar(main, osm_name) or any(names_similar(a, osm_name, strict=True) for a in aliases):
                return (d, site, "name")
    return None


def clean_aliases(candidate):
    """Pick a few distinct aliases to publish, shortest first.

    Divers' log entries often wrap the site's name in a country, region or
    entry number, so the shortest versions tend to be the cleanest. Aliases
    that only differ from the main name, or each other, by case or
    punctuation are dropped.
    """
    seen = {normalise_name(candidate.get("name", ""))}
    out = []
    for alias in sorted(candidate.get("aliases") or [], key=lambda a: (len(a), a)):
        alias = " ".join(alias.split())
        key = normalise_name(alias)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(alias)
        if len(out) == MAX_ALIASES:
            break
    return out


def read_skip(path):
    """Read the list of candidate ids to leave out, one per line.

    Anything after a # is a comment, which should say why.
    """
    skip = set()
    if not path or not os.path.exists(path):
        return skip
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#", 1)[0].strip()
            if line:
                skip.add(int(line))
    return skip


def to_feature(candidate, index):
    """Convert an unmatched candidate to a GeoJSON feature."""
    props = {
        "name": " ".join(candidate["name"].split()),
        "confidence": candidate["confidence"],
        "aliases": clean_aliases(candidate),
    }
    nearby = index.near(candidate["lat"], candidate["lng"], REPORT_M)
    if nearby:
        d, site = nearby[0]
        props["nearest_osm"] = {"id": site["id"], "name": site["name"], "distance_m": round(d)}
    return {
        "type": "Feature",
        "id": f"{SOURCE}/{candidate['id']}",
        "geometry": {"type": "Point", "coordinates": [round(candidate["lng"], 6), round(candidate["lat"], 6)]},
        "properties": props,
    }


def build(sites, candidates, skip=frozenset()):
    """Return (features, stats) for the candidates that are not yet mapped."""
    index = SiteIndex(sites.get("features", []))
    features = []
    stats = {"candidates": 0, "near": 0, "name": 0, "skipped": 0, "todo": 0}
    for c in candidates:
        stats["candidates"] += 1
        if c["id"] in skip:
            stats["skipped"] += 1
            continue
        found = match(c, index)
        if found:
            stats[found[2]] += 1
            continue
        features.append(to_feature(c, index))
    features.sort(key=lambda f: int(f["id"].split("/")[1]))
    stats["todo"] = len(features)
    return features, stats


def render(features, sites_osm_base):
    """Render the file: a header line, one feature per line, a footer."""
    header = {
        "type": "FeatureCollection",
        "source": SOURCE,
        "name": "Sites still to map in OpenStreetMap",
        "source_url": SOURCE_URL,
        "attribution": "Dive sites from dive-sites.net (divelogs.de), used with permission",
        "osm_base": sites_osm_base,
        "count": len(features),
    }
    head = json.dumps(header, ensure_ascii=False, separators=(",", ":"))
    lines = [head[:-1] + ',"features":[']
    body = [json.dumps(f, ensure_ascii=False, separators=(",", ":")) for f in features]
    lines += [line + "," for line in body[:-1]] + body[-1:]
    lines.append("]}")
    return "\n".join(lines) + "\n"


def read_candidates(path):
    """Read a dive-sites.net export: either {"sites": [...]} or a bare list."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return data["sites"] if isinstance(data, dict) else data


def main(argv=None):
    """Match the candidates against the extract and write the to-do file."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sites", required=True, help="the extract, sites.geojson")
    parser.add_argument("--candidates", required=True, help="the candidate sites, as JSON")
    parser.add_argument("--skip", help="file of candidate ids to leave out")
    parser.add_argument("--out", required=True, help="output GeoJSON path")
    args = parser.parse_args(argv)

    with open(args.sites, encoding="utf-8") as fh:
        sites = json.load(fh)
    features, stats = build(sites, read_candidates(args.candidates), read_skip(args.skip))

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render(features, sites.get("osm_base", "")))
    print(f"To map: {stats['todo']} of {stats['candidates']} candidates "
          f"(matched {stats['near']} by distance, {stats['name']} by name, skipped {stats['skipped']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
