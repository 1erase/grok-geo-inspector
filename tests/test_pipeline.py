import json
import unittest
from pathlib import Path

from grok_geo.geometry_audit import audit_geojson_data


class PipelineTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "examples/synthetic-dsm.geojson"
        self.data = json.loads(path.read_text(encoding="utf-8"))
        self.first = self.data["features"][0]

    def test_export(self):
        report = audit_geojson_data(self.data)
        self.assertEqual(report.issues, [])
        self.assertEqual([f.height_m for f in report.features], [36.5, 8.33, 15.3, 33.32])
        self.assertEqual(report.to_dict()["avg_height_m"], 23.36)

    def test_aliases_and_estimates(self):
        self.first.update(id=0, properties=dict(height_m=36.5, height=10, floors_est=1))
        item = audit_geojson_data(self.data)
        self.assertEqual(item.features[0].feature_id, "0")
        self.assertEqual(item.features[0].height_m, 36.5)
        self.assertEqual(item.features[0].floors_source, "estimated")
        self.assertFalse(item.issues)
        for invalid in [None, True, -1, 0, "", "NaN"]:
            self.first["properties"]["height_m"] = invalid
            self.assertEqual(audit_geojson_data(self.data).features[0].height_m, 10)
        self.first["properties"] = {"elevation": 90}
        self.assertEqual(audit_geojson_data(self.data).issues[0].code, "MISSING_HEIGHT")

    def test_bounded_digest_and_target(self):
        self.data["features"] = [
            dict(self.first, id=str(i), properties=dict(height_m=42, floors=3, private_note="omit"))
            for i in range(1, 51)
        ]
        report = audit_geojson_data(self.data)
        digest = report.to_llm_digest(max_issues=4)
        self.assertEqual(len(digest["features"]), 40)
        self.assertEqual(digest["omitted_issues_in_scope"], 46)
        self.assertNotIn("private_note", json.dumps(digest))
        self.assertNotIn("source", digest)
        for key in ("41", "50"):
            d = report.to_llm_digest(feature_id=key)
            self.assertEqual(d["feature_count"], 50)
            self.assertEqual([f["feature_id"] for f in d["features"]], [key])
            self.assertEqual([i["code"] for i in d["issues"]], ["HEIGHT_FLOOR_MISMATCH"])
        with self.assertRaises(ValueError):
            report.to_llm_digest(feature_id="999")
        self.data["features"].append(self.data["features"][0])
        with self.assertRaises(ValueError):
            audit_geojson_data(self.data).to_llm_digest(feature_id="1")
