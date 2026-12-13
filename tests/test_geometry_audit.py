import unittest
from pathlib import Path

from grok_geo.geometry_audit import audit_geojson_data, audit_geojson_file

SAMPLE_PATH = Path(__file__).resolve().parent.parent / "examples" / "gf7_sample_tile.geojson"


class TestGeometryAudit(unittest.TestCase):
    def test_sample_tile_detects_expected_issues(self) -> None:
        report = audit_geojson_file(SAMPLE_PATH, min_area_m2=25.0)
        self.assertEqual(report.feature_count, 4)
        self.assertEqual(report.polygon_count, 4)
        self.assertEqual(report.crs_detected, "Projected Planar (meters)")

        codes = {(i.feature_id, i.code) for i in report.issues}
        self.assertIn(("BLDG_002", "HEIGHT_FLOOR_MISMATCH"), codes)
        self.assertIn(("CANOPY_NOISE_003", "TINY_FOOTPRINT"), codes)
        self.assertIn(("BLDG_UNCLOSED_004", "UNCLOSED_RING"), codes)
        self.assertIn(("BLDG_UNCLOSED_004", "MISSING_HEIGHT"), codes)

        # Tower A1 is 40m x 25m = 1000 m^2 with no issues
        b1 = next(f for f in report.features if f.feature_id == "BLDG_001")
        self.assertAlmostEqual(b1.area_m2, 1000.0, places=1)
        self.assertFalse(any(i.feature_id == "BLDG_001" for i in report.issues))

    def test_wgs84_projection_area_estimate(self) -> None:
        # ~0.001 deg lat (~111.3m) x ~0.001 deg lon at lat 40 (~85.3m) -> ~9495 m^2
        geojson = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "id": "WGS_1",
                    "properties": {"height": 24, "floors": 7},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [116.390, 40.000],
                                [116.391, 40.000],
                                [116.391, 40.001],
                                [116.390, 40.001],
                                [116.390, 40.000],
                            ]
                        ],
                    },
                }
            ],
        }
        report = audit_geojson_data(geojson)
        self.assertEqual(report.crs_detected, "WGS84 (EPSG:4326)")
        self.assertGreater(report.total_area_m2, 9000.0)
        self.assertLess(report.total_area_m2, 10000.0)
        self.assertEqual(len(report.issues), 0)


if __name__ == "__main__":
    unittest.main()
