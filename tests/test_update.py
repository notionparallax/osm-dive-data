# SPDX-License-Identifier: GPL-2.0
# AI-generated (Claude)
"""Tests for scripts/update.py. Run with: python -m unittest discover tests"""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import update  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "overpass-sample.json")


def load_fixture():
    """Return the saved Overpass response used by these tests."""
    with open(FIXTURE, encoding="utf-8") as fh:
        return json.load(fh)


class FilterTests(unittest.TestCase):
    """The rules that decide what counts as a dive site."""

    def test_divespot_kept_even_for_a_business(self):
        self.assertTrue(update.is_dive_site({"amenity": "dive_centre", "scuba_diving:divespot": "yes"}))

    def test_divespot_no_is_dropped(self):
        self.assertFalse(update.is_dive_site({"scuba_diving:divespot": "no", "sport": "scuba_diving"}))

    def test_sport_in_a_list_is_kept(self):
        self.assertTrue(update.is_dive_site({"sport": "swimming;scuba_diving"}))
        self.assertTrue(update.is_dive_site({"sport": "swimming; scuba_diving"}))

    def test_other_sports_are_dropped(self):
        self.assertFalse(update.is_dive_site({"sport": "free_diving"}))
        self.assertFalse(update.is_dive_site({"sport": "scuba_diving_club"}))

    def test_businesses_without_divespot_are_dropped(self):
        self.assertFalse(update.is_dive_site({"sport": "scuba_diving", "shop": "scuba_diving"}))
        self.assertFalse(update.is_dive_site({"sport": "scuba_diving", "amenity": "dive_centre"}))
        self.assertFalse(update.is_dive_site({"sport": "scuba_diving", "club": "sport"}))

    def test_lodging_offices_and_schools_without_divespot_are_dropped(self):
        for extra in ({"tourism": "hotel"}, {"office": "company"}, {"amenity": "school"},
                      {"leisure": "resort"}, {"tourism": "guest_house"}):
            with self.subTest(extra=extra):
                self.assertFalse(update.is_dive_site({"sport": "scuba_diving", **extra}))

    def test_buildings_without_divespot_are_dropped_unless_a_pool(self):
        sport = {"sport": "scuba_diving"}
        self.assertFalse(update.is_dive_site({**sport, "building": "yes", "name": "Dive-Tribe"}))
        self.assertFalse(update.is_dive_site({**sport, "building": "yes"}))
        self.assertTrue(update.is_dive_site({**sport, "building": "yes", "leisure": "sports_centre",
                                             "name": "Nemo 33"}))
        self.assertTrue(update.is_dive_site({**sport, "building": "sports_hall"}))
        self.assertTrue(update.is_dive_site({**sport, "building": "yes", "tourism": "aquarium"}))

    def test_business_names_without_divespot_are_dropped(self):
        for name in ("Dive-Tribe Dive Center", "Club de plongée d'Agay", "Tauchbasis Stechlinsee",
                     "Rainbow Divers", "Scuba Madeira", "Pisces Diving", "Duikteam Lith",
                     "Centrum Nurkowe Ustka", "Дайвинг-центр Катран", "初島ダイビングセンター"):
            with self.subTest(name=name):
                self.assertFalse(update.is_dive_site({"sport": "scuba_diving", "name": name}))

    def test_site_like_names_and_tags_are_kept(self):
        for name in ("Pendennis Shore Dive", "Dive site", "Fosse de Plongée", "Ko Thian - Scuba Diving",
                     "Hausriff Zabargad Beach Resort", "石朗潛水區", "Bar Reef", "Nemo 33"):
            with self.subTest(name=name):
                self.assertTrue(update.is_dive_site({"sport": "scuba_diving", "name": name}))
        self.assertTrue(update.is_dive_site({"sport": "scuba_diving", "name": "Gili Divers Biorock",
                                             "scuba_diving:type": "artificial"}))

    def test_divespot_keeps_a_business_name(self):
        self.assertTrue(update.is_dive_site({"scuba_diving:divespot": "yes",
                                             "name": "Traunsee - Hotel Traunsee"}))


class BuildTests(unittest.TestCase):
    """Converting a whole Overpass response."""

    def setUp(self):
        self.features = update.build_features(load_fixture())
        self.ids = [f["id"] for f in self.features]

    def test_expected_sites_and_order(self):
        self.assertEqual(self.ids, ["node/101", "node/103", "node/106", "node/429831145", "way/5001"])

    def test_way_uses_its_centre(self):
        way = self.features[-1]
        self.assertEqual(way["geometry"]["coordinates"], [9.13, 53.69])

    def test_all_tags_and_metadata_are_kept(self):
        duck = self.features[3]
        self.assertEqual(duck["properties"]["tags"]["scuba_diving:depth"], "23.5m")
        self.assertEqual(duck["properties"]["version"], 4)
        self.assertEqual(duck["properties"]["timestamp"], "2023-04-02T09:11:00Z")


class OutputTests(unittest.TestCase):
    """The written file: valid, one feature per line, and repeatable."""

    def run_update(self, out, *extra):
        """Run main() against the fixture and return its exit code."""
        return update.main(["--out", out, "--input", FIXTURE, *extra])

    def test_output_is_valid_geojson_with_one_feature_per_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "sites.geojson")
            self.assertEqual(self.run_update(out), 0)
            with open(out, encoding="utf-8") as fh:
                text = fh.read()
            data = json.loads(text)
            self.assertEqual(data["type"], "FeatureCollection")
            self.assertEqual(data["count"], 5)
            self.assertEqual(len(data["features"]), 5)
            lines = text.splitlines()
            self.assertEqual(len(lines), 5 + 2)  # header, features, footer
            self.assertNotIn("\r", text)

    def test_running_twice_gives_identical_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = os.path.join(tmp, "a.geojson"), os.path.join(tmp, "b.geojson")
            self.run_update(a)
            self.run_update(b)
            with open(a, "rb") as fa, open(b, "rb") as fb:
                self.assertEqual(fa.read(), fb.read())

    def test_unchanged_data_is_not_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "sites.geojson")
            self.run_update(out)
            before = os.path.getmtime(out)
            os.utime(out, (before - 100, before - 100))
            self.run_update(out)
            self.assertEqual(os.path.getmtime(out), before - 100)


class SafetyTests(unittest.TestCase):
    """The check that stops a bad run from wiping out sites."""

    def test_small_drop_is_allowed(self):
        update.check_drop(4000, 3990)

    def test_large_fractional_drop_is_refused(self):
        with self.assertRaises(RuntimeError):
            update.check_drop(1000, 900)

    def test_large_absolute_drop_is_refused(self):
        with self.assertRaises(RuntimeError):
            update.check_drop(100000, 99700)

    def test_first_run_has_nothing_to_compare(self):
        update.check_drop(None, 5)


class ValidateTests(unittest.TestCase):
    """Malformed output is caught before it is written."""

    def test_duplicate_ids_are_refused(self):
        f = {"id": "node/1", "geometry": {"coordinates": [0, 0]}}
        with self.assertRaises(ValueError):
            update.validate([f, dict(f)])

    def test_out_of_range_positions_are_refused(self):
        with self.assertRaises(ValueError):
            update.validate([{"id": "node/1", "geometry": {"coordinates": [200, 0]}}])

    def test_empty_result_is_refused(self):
        with self.assertRaises(ValueError):
            update.validate([])


if __name__ == "__main__":
    unittest.main()
