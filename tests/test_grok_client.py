import io
import json
import os
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from grok_geo.cli import main as cli_main
from grok_geo.grok_client import GrokAPIError, GrokClient

SAMPLE_PATH = Path(__file__).resolve().parent.parent / "examples" / "gf7_sample_tile.geojson"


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
        with patch("sys.stdout", buf):
            code = cli_main(["audit", str(SAMPLE_PATH), "--offline", "--json"])
        self.assertEqual(code, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["feature_count"], 4)
        self.assertGreaterEqual(parsed["issue_counts"]["error"], 1)


if __name__ == "__main__":
    unittest.main()
