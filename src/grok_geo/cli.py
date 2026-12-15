"""Command-line interface for grok-geo-inspector."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .geometry_audit import AuditReport, audit_geojson_file
from .grok_client import DEFAULT_MODEL, GrokAPIError, GrokClient


def _format_local_markdown(report: AuditReport) -> str:
    d = report.to_dict()
    lines = [
        f"# Spatial QA Report: `{report.source}`",
        f"- **CRS Detected**: {report.crs_detected}",
        f"- **Features / Polygons**: {report.feature_count} / {report.polygon_count}",
        f"- **Total Footprint Area**: {d['total_area_m2']} m^2",
        f"- **Average Height**: {d['avg_height_m']} m" if d["avg_height_m"] is not None else "- **Average Height**: N/A",
        f"- **Issues**: {d['issue_counts']['error']} error(s), {d['issue_counts']['warning']} warning(s)",
    ]
    if report.issues:
        lines.append("## Detected Geometry & Attribute Issues")
        for issue in report.issues:
            lines.append(
                f"- **[{issue.severity.upper()}] `{issue.code}`** (`{issue.feature_id}`): {issue.message}"
            )
    else:
        lines.append("## Detected Geometry & Attribute Issues")
        lines.append("- No deterministic geometry or attribute anomalies detected.")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="grok-geo",
        description="Hybrid spatial geometry QA & xAI Grok reasoning CLI for GeoJSON 3D building datasets.",
    )
    parser.add_argument("-V", "--version", action="version", version=f"grok-geo {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # audit
    p_audit = sub.add_parser("audit", help="Run deterministic QA + xAI Grok diagnosis on a GeoJSON file")
    p_audit.add_argument("input", help="Path to .geojson / .json file")
    p_audit.add_argument("--model", default=DEFAULT_MODEL, help=f"xAI Grok model (default: {DEFAULT_MODEL})")
    p_audit.add_argument("--min-area", type=float, default=25.0, help="Min building area threshold in m^2 (default: 25)")
    p_audit.add_argument("--max-height", type=float, default=300.0, help="Max expected height in meters (default: 300)")
    p_audit.add_argument("--offline", action="store_true", help="Skip xAI Grok API call and run deterministic QA only")
    p_audit.add_argument("--json", action="store_true", dest="as_json", help="Output structured JSON")
    p_audit.add_argument("-o", "--output", help="Optional path to save the QA report")

    # ask
    p_ask = sub.add_parser("ask", help="Ask xAI Grok a natural-language question about a GeoJSON dataset")
    p_ask.add_argument("input", help="Path to .geojson / .json file")
    p_ask.add_argument("question", help="Natural-language question about buildings, anomalies, or thresholds")
    p_ask.add_argument("--feature-id", help="Select one exact building ID before summarizing")
    p_ask.add_argument("--preview", action="store_true", help="Print the local digest without contacting xAI")
    p_ask.add_argument("--model", default=DEFAULT_MODEL, help=f"xAI Grok model (default: {DEFAULT_MODEL})")
    p_ask.add_argument("--min-area", type=float, default=25.0, help="Min building area threshold in m^2")

    # stats
    p_stats = sub.add_parser("stats", help="Print local deterministic spatial stats & issue digest (no API call)")
    p_stats.add_argument("input", help="Path to .geojson / .json file")
    p_stats.add_argument("--min-area", type=float, default=25.0, help="Min building area threshold in m^2")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "stats":
        report = audit_geojson_file(args.input, min_area_m2=args.min_area)
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "audit":
        report = audit_geojson_file(args.input, min_area_m2=args.min_area, max_height_m=args.max_height)
        if args.offline:
            output_text = (
                json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
                if args.as_json
                else _format_local_markdown(report)
            )
        else:
            client = GrokClient(model=args.model)
            try:
                grok_reply = client.analyze_spatial_audit(report.to_llm_digest(), as_json=args.as_json)
            except GrokAPIError as exc:
                print(f"[Error] {exc}", file=sys.stderr)
                return 2
            if args.as_json:
                try:
                    grok_parsed = json.loads(grok_reply)
                except json.JSONDecodeError:
                    grok_parsed = {"raw_response": grok_reply}
                combined = {"deterministic_qa": report.to_dict(), "grok_analysis": grok_parsed}
                output_text = json.dumps(combined, ensure_ascii=False, indent=2)
            else:
                output_text = _format_local_markdown(report) + "\n## xAI Grok QA Diagnosis\n" + grok_reply + "\n"

        if args.output:
            Path(args.output).write_text(output_text, encoding="utf-8")
            print(f"Report written to {args.output}")
        else:
            print(output_text)
        return 0

    if args.command == "ask":
        report = audit_geojson_file(args.input, min_area_m2=args.min_area)
        try:
            digest = report.to_llm_digest(feature_id=args.feature_id)
        except ValueError as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 2
        if args.preview:
            print(json.dumps(digest, ensure_ascii=False, indent=2))
            return 0
        client = GrokClient(model=args.model)
        try:
            answer = client.answer_spatial_question(digest, args.question)
        except GrokAPIError as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 2
        print(answer)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
