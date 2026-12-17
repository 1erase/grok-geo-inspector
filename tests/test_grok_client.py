import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from grok_geo.cli import main as cli_main
from grok_geo.grok_client import GrokAPIError, GrokClient

SAMPLE_PATH = Path(__file__).resolve().parent.parent / "examples" / "gf7_sample_tile.geojson"
SYNTHETIC_DSM_PATH = Path(__file__).resolve().parent.parent / "examples" / "synthetic-dsm.geojson"


class TestGrokClientAndCLI(unittest.TestCase):
    def test_missing_api_key_raises_clear_error(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            client = GrokClient(api_key="")
            with self.assertRaises(GrokAPIError) as ctx:
                client.chat([{"role": "user", "content": "hi"}])
            self.assertIn("XAI_API_KEY", str(ctx.exception))

    def test_grok_api_request_format_and_response(self) -> None:
        fake_response = MagicMock()
        fake_response.read.return_value = json.dumps(
            {"choices": [{"message": {"content": '{"summary":"QA ok","risk_level":"medium"}'}}]}
        ).encode("utf-8")
        fake_response.__enter__.return_value = fake_response

        captured_req = {}

        def fake_urlopen(req, timeout=60):
            captured_req["url"] = req.full_url
            captured_req["auth"] = req.get_header("Authorization")
            captured_req["body"] = json.loads(req.data.decode("utf-8"))
            return fake_response

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            client = GrokClient(api_key="xai-test-key", model="grok-3-mini")
            reply = client.analyze_spatial_audit({"feature_count": 2}, as_json=True)

        self.assertEqual(captured_req["url"], "https://api.x.ai/v1/chat/completions")
        self.assertEqual(captured_req["auth"], "Bearer xai-test-key")
        self.assertEqual(captured_req["body"]["model"], "grok-3-mini")
        self.assertEqual(captured_req["body"]["response_format"], {"type": "json_object"})
        self.assertIn("risk_level", reply)

    def test_cli_offline_audit_json(self) -> None:
        buf = io.StringIO()
        with patch("urllib.request.urlopen", side_effect=AssertionError("Offline mode must not call network")):
            with patch("sys.stdout", buf):
                code = cli_main(["audit", str(SAMPLE_PATH), "--offline", "--json"])
        self.assertEqual(code, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["feature_count"], 4)
        self.assertGreaterEqual(parsed["issue_counts"]["error"], 1)

    def test_cli_ask_auto_focuses_mentioned_ids_beyond_40_and_strips_private_props(self) -> None:
        features = []
        for i in range(1, 56):
            fid = f"BLDG_{i:03d}"
            w = 10.0 + i
            ring = [[0, 0], [w, 0], [w, 10.0], [0, 10.0], [0, 0]]
            features.append(
                {
                    "type": "Feature",
                    "id": fid,
                    "properties": {"height_m": 20.0 + i * 0.5, "client_secret": f"SECRET_{i}"},
                    "geometry": {"type": "Polygon", "coordinates": [ring]},
                }
            )
        with tempfile.TemporaryDirectory() as tmp:
            geo_path = Path(tmp) / "tile55.geojson"
            geo_path.write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")

            buf = io.StringIO()
            with patch("sys.stdout", buf):
                code = cli_main(
                    [
                        "ask",
                        str(geo_path),
                        "What are the areas and heights of BLDG_041 and BLDG_055?",
                        "--preview",
                    ]
                )
            self.assertEqual(code, 0)
            digest = json.loads(buf.getvalue())
            self.assertEqual(digest["feature_count"], 55)
            shown_ids = {f["feature_id"] for f in digest["features"]}
            self.assertIn("BLDG_041", shown_ids)
            self.assertIn("BLDG_055", shown_ids)
            self.assertNotIn("SECRET_", buf.getvalue())
            self.assertNotIn("source", digest)

    def test_cli_dry_run_and_anonymize_never_expose_api_key_or_real_ids(self) -> None:
        buf = io.StringIO()
        with patch.dict(os.environ, {"XAI_API_KEY": "xai-do-not-print-secret"}, clear=False):
            with patch("urllib.request.urlopen", side_effect=AssertionError("Dry-run must not open network")):
                with patch("sys.stdout", buf):
                    code = cli_main(["audit", str(SYNTHETIC_DSM_PATH), "--anonymize", "--dry-run"])
        self.assertEqual(code, 0)
        raw = buf.getvalue()
        self.assertNotIn("xai-do-not-print-secret", raw)
        self.assertNotIn("B0001", raw)
        preview = json.loads(raw)
        self.assertEqual(preview["headers_sent"]["Authorization"], "<redacted: Bearer $XAI_API_KEY>")
        self.assertIn("ANON_0001", preview["payload"]["messages"][1]["content"])


if __name__ == "__main__":
    unittest.main()
