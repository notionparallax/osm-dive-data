# SPDX-License-Identifier: GPL-2.0
# AI-generated (Claude)
"""Tests for scripts/match.py. Run with: python -m unittest discover tests"""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import match  # noqa: E402


def osm_site(osm_id, lat, lon, **tags):
    """Return an extract feature at a point, with the given tags."""
    return {"type": "Feature", "id": osm_id,
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {"tags": tags}}


def candidate(cid, name, lat, lng, confidence=20, aliases=()):
    """Return a candidate in dive-sites.net's format."""
    return {"id": cid, "name": name, "lat": lat, "lng": lng,
            "confidence": confidence, "aliases": list(aliases)}


# Gordons Bay, Sydney. 0.001 degrees of latitude is about 111 m.
LAT, LON = -33.9155, 151.2635
SITES = {"type": "FeatureCollection", "osm_base": "2026-12-19T00:00:00Z", "features": [
    osm_site("node/1", LAT, LON, name="Gordon's Bay Underwater Trail"),
    osm_site("node/2", LAT + 0.010, LON, name="Clovelly Pool", alt_name="Clovelly Bommie"),
    {"type": "Feature", "id": "way/3", "geometry": None, "properties": {"tags": {"name": "No point"}}},
]}


class NameTests(unittest.TestCase):
    """Normalising and comparing names."""

    def test_apostrophes_case_and_accents_fold_away(self):
        self.assertEqual(match.normalise_name("Gordon's  Bay"), "gordons bay")
        self.assertEqual(match.normalise_name("Gordon\u2019s Bay"), "gordons bay")
        self.assertEqual(match.normalise_name("Sec Pâté"), "sec pate")

    def test_similar_spellings_match(self):
        self.assertTrue(match.names_similar("kudhimaa wreck", "kudhi maa wreck"))

    def test_a_name_inside_a_longer_one_matches(self):
        self.assertTrue(match.names_similar("kreidesee", "d hemmoor kreidesee e1"))

    def test_generic_words_alone_do_not_match(self):
        self.assertFalse(match.names_similar("whale rock", "nudi rock"))
        self.assertFalse(match.names_similar("reef", "house reef"))

    def test_strict_needs_the_same_words(self):
        self.assertFalse(match.names_similar("zurrieq", "sikka xellugija zurrieq", strict=True))
        self.assertTrue(match.names_similar("sand bar", "sand bar", strict=True))

    def test_osm_names_include_alternatives(self):
        self.assertEqual(match.osm_names({"name": "A", "alt_name": "B;C", "name:de": "D", "sport": "x"}),
                         {"a", "b", "c", "d"})


class MatchTests(unittest.TestCase):
    """Deciding which candidates are already mapped."""

    def setUp(self):
        self.index = match.SiteIndex(SITES["features"])

    def test_a_site_very_close_matches_whatever_its_name(self):
        found = match.match(candidate(1, "Something else", LAT + 0.001, LON), self.index)
        self.assertEqual((found[1]["id"], found[2]), ("node/1", "near"))

    def test_a_similar_name_further_away_matches(self):
        found = match.match(candidate(2, "Clovelly Bommie", LAT + 0.016, LON), self.index)
        self.assertEqual((found[1]["id"], found[2]), ("node/2", "name"))

    def test_a_different_name_further_away_does_not_match(self):
        self.assertIsNone(match.match(candidate(3, "Shark Point", LAT + 0.016, LON), self.index))

    def test_an_alias_matches_only_exactly(self):
        c = candidate(4, "Somewhere", LAT + 0.016, LON, aliases=["Clovelly", "Clovelly Pool"])
        self.assertEqual(match.match(c, self.index)[1]["id"], "node/2")
        c = candidate(5, "Somewhere", LAT + 0.016, LON, aliases=["Clovelly"])
        self.assertIsNone(match.match(c, self.index))

    def test_a_similar_name_too_far_away_does_not_match(self):
        self.assertIsNone(match.match(candidate(6, "Clovelly Pool", LAT + 0.05, LON), self.index))


class BuildTests(unittest.TestCase):
    """Building the list of sites still to map."""

    def setUp(self):
        self.candidates = [
            candidate(30, "Shark Point", LAT + 0.016, LON, confidence=40,
                      aliases=["shark point", "Shark Pt", "Sydney / Clovelly / Shark Point - entry"]),
            candidate(10, "Gordons Bay", LAT, LON + 0.0005),
            candidate(20, "Wedding Cake Island", LAT - 0.03, LON + 0.01, confidence=7),
        ]

    def test_only_unmatched_candidates_are_listed_in_id_order(self):
        features, stats = match.build(SITES, self.candidates)
        self.assertEqual([f["id"] for f in features], ["dive-sites.net/20", "dive-sites.net/30"])
        self.assertEqual((stats["near"], stats["todo"]), (1, 2))

    def test_skipped_ids_are_left_out(self):
        features, stats = match.build(SITES, self.candidates, skip={30})
        self.assertEqual([f["id"] for f in features], ["dive-sites.net/20"])
        self.assertEqual(stats["skipped"], 1)

    def test_feature_carries_name_confidence_aliases_and_nearest_site(self):
        features, _ = match.build(SITES, self.candidates)
        props = features[1]["properties"]
        self.assertEqual(props["confidence"], 40)
        self.assertEqual(props["aliases"], ["Shark Pt", "Sydney / Clovelly / Shark Point - entry"])
        self.assertEqual(props["nearest_osm"]["id"], "node/2")
        self.assertNotIn("nearest_osm", features[0]["properties"])

    def test_aliases_are_capped(self):
        c = candidate(1, "X", 0, 0, aliases=[f"Alias {i}" for i in range(20)])
        self.assertEqual(len(match.clean_aliases(c)), match.MAX_ALIASES)

    def test_read_skip_ignores_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "skip.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("# reasons go after the id\n30  # duplicate of 31\n\n")
            self.assertEqual(match.read_skip(path), {30})
            self.assertEqual(match.read_skip(os.path.join(tmp, "missing.txt")), set())


class FileTests(unittest.TestCase):
    """The whole script, from files to a file."""

    def test_main_writes_one_feature_per_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            sites, cands, out = (os.path.join(tmp, n) for n in ("sites.geojson", "c.json", "todo.geojson"))
            with open(sites, "w", encoding="utf-8") as fh:
                json.dump(SITES, fh)
            with open(cands, "w", encoding="utf-8") as fh:
                json.dump({"success": True, "sites": [candidate(7, "Shark Point", LAT + 0.016, LON)]}, fh)
            self.assertEqual(match.main(["--sites", sites, "--candidates", cands, "--out", out]), 0)
            with open(out, encoding="utf-8") as fh:
                lines = fh.read().splitlines()
            data = json.loads("\n".join(lines))
            self.assertEqual(len(lines), 3)
            self.assertEqual(data["count"], 1)
            self.assertEqual(data["osm_base"], "2026-12-19T00:00:00Z")
            self.assertEqual(data["features"][0]["id"], "dive-sites.net/7")


if __name__ == "__main__":
    unittest.main()
