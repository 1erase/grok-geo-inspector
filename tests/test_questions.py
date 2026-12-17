"""Offline regression checks for the public synthetic fixture."""
import io
import json
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch

from grok_geo.cli import main
from grok_geo.geometry_audit import audit_geojson_file

SOURCE = Path(__file__).resolve().parents[1] / "examples" / "synthetic-dsm.geojson"


class QuestionTests(unittest.TestCase):
    def setUp(self):
        self.report = audit_geojson_file(SOURCE)
        self.args = ["ask", str(SOURCE), "Compare b0004, B0001 and B0004", "--anonymize"]

    def test_http_preview_matches_mocked_send(self):
        buf = io.StringIO()
        with patch("urllib.request.urlopen", side_effect=AssertionError), redirect_stdout(buf):
            self.assertEqual(main(self.args + ["--dry-run"]), 0)
            body = json.loads(buf.getvalue())["payload"]
            with patch("grok_geo.cli.GrokClient.chat", return_value="ok") as chat:
                self.assertEqual(main(self.args), 0)
        self.assertEqual(body["messages"], chat.call_args.kwargs["messages"])
        content = body["messages"][1]["content"]
        self.assertIn("Compare ANON_0004, ANON_0001 and ANON_0004", content)
        self.assertNotIn("b0004", content.lower())
        self.assertNotIn("b0001", content.lower())

    def test_invalid_endpoint_stops_before_request(self):
        for invalid in ("", " ", "https://test.invalid/?key=example", "https://u:p@test.invalid"):
            with patch.dict("os.environ", {"XAI_BASE_URL": invalid}), redirect_stderr(io.StringIO()):
                with patch("urllib.request.urlopen") as send:
                    self.assertEqual(main(self.args), 2)
                    send.assert_not_called()

    def test_limit_rejects_before_send(self):
        with patch("grok_geo.cli.GrokClient") as client, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(self.args + ["--max-features", "1"]), 2)
            client.assert_not_called()
            self.assertIn("--max-features", err.getvalue())
        digest = self.report.to_llm_digest(max_features=2, focus_feature_ids=["B0001", "B0004"])
        self.assertEqual(len(digest["features"]), 2)

    def test_literal_tokens_and_explicit_selection(self):
        for feat, fid in zip(self.report.features, ["0", "Q.2", "Q.25", "Q.2/A"]):
            feat.feature_id = fid
        text, ids = self.report.prepare_question("对比0与q.2/A, Q.25 and Q.2", anonymize=True)
        self.assertEqual(text, "对比ANON_0001与ANON_0004, ANON_0003 and ANON_0002")
        self.assertEqual(ids, ["0", "Q.2/A", "Q.25", "Q.2"])
        buf = io.StringIO()
        with redirect_stdout(buf), patch("urllib.request.urlopen", side_effect=AssertionError):
            self.assertEqual(main(self.args + ["--feature-id", "B0001", "--dry-run"]), 0)
        self.assertNotIn("b0004", buf.getvalue().lower())

    def test_duplicate_and_reserved_ids(self):
        self.report.features[1].feature_id = "b0001"
        with self.assertRaises(ValueError):
            self.report.prepare_question("B0001", anonymize=True)
        self.report.features[1].feature_id = "ANON_0001"
        with self.assertRaises(ValueError):
            self.report.to_llm_digest(anonymize=True)
