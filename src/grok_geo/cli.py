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


def _add_query_and_privacy_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--feature-id", help="Select one exact building ID before summarizing")
    p.add_argument("--max-features", type=int, default=40, help="Max features in outbound digest (default: 40)")
    p.add_argument("--max-issues", type=int, default=80, help="Max issues in outbound digest (default: 80)")
    p.add_argument(
        "--anonymize",
        action="store_true",
        help="Pseudonymize feature IDs (ANON_0001...) in the digest and standalone ID mentions in questions",
    )
    p.add_argument("--preview", action="store_true", help="Print the local digest JSON without contacting xAI")
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview sanitized outbound xAI HTTP request JSON locally without making any network call",
    )


def _write_or_print(text: str, output_path: str | None) -> None:
    if output_path:
        Path(output_path).write_text(text, encoding="utf-8")
        print(f"Report written to {output_path}")
    else:
        print(text)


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
    _add_query_and_privacy_args(p_audit)

    # ask
    p_ask = sub.add_parser("ask", help="Ask xAI Grok a natural-language question about a GeoJSON dataset")
    p_ask.add_argument("input", help="Path to .geojson / .json file")
    p_ask.add_argument("question", help="Natural-language question about buildings, anomalies, or thresholds")
    p_ask.add_argument("--model", default=DEFAULT_MODEL, help=f"xAI Grok model (default: {DEFAULT_MODEL})")
    p_ask.add_argument("--min-area", type=float, default=25.0, help="Min building area threshold in m^2")
    p_ask.add_argument("-o", "--output", help="Optional path to save the answer or preview")
    _add_query_and_privacy_args(p_ask)

    # stats
    p_stats = sub.add_parser("stats", help="Print local deterministic spatial stats & issue digest (no API call)")
    p_stats.add_argument("input", help="Path to .geojson / .json file")
    p_stats.add_argument("--min-area", type=float, default=25.0, help="Min building area threshold in m^2")
    p_stats.add_argument("--feature-id", help="Filter local stats output to one exact building ID")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "stats":
        report = audit_geojson_file(args.input, min_area_m2=args.min_area)
        if args.feature_id is not None:
            try:
                digest = report.to_llm_digest(feature_id=args.feature_id)
            except ValueError as exc:
                print(f"[Error] {exc}", file=sys.stderr)
                return 2
            print(json.dumps(digest, ensure_ascii=False, indent=2))
            return 0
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
            _write_or_print(output_text, args.output)
            return 0

        try:
            digest = report.to_llm_digest(
                max_features=args.max_features,
                feature_id=args.feature_id,
                max_issues=args.max_issues,
                anonymize=args.anonymize,
            )
        except ValueError as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 2

        if args.preview:
            _write_or_print(json.dumps(digest, ensure_ascii=False, indent=2), args.output)
            return 0

        try:
            client = GrokClient(model=args.model)
        except GrokAPIError as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 2
        if args.dry_run:
            messages = client.build_audit_messages(digest, as_json=args.as_json)
            preview = client.preview_request(messages, temperature=0.15, json_mode=args.as_json)
            _write_or_print(json.dumps(preview, ensure_ascii=False, indent=2), args.output)
            return 0

        try:
            grok_reply = client.analyze_spatial_audit(digest, as_json=args.as_json)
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

        _write_or_print(output_text, args.output)
        return 0

    if args.command == "ask":
        report = audit_geojson_file(args.input, min_area_m2=args.min_area)
        try:
            question, auto_ids = report.prepare_question(args.question, anonymize=args.anonymize)
            digest = report.to_llm_digest(
                max_features=args.max_features,
                feature_id=args.feature_id,
                focus_feature_ids=auto_ids or None,
                max_issues=args.max_issues,
                anonymize=args.anonymize,
            )
        except ValueError as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 2

        if args.preview:
            _write_or_print(json.dumps(digest, ensure_ascii=False, indent=2), args.output)
            return 0

        try:
            client = GrokClient(model=args.model)
        except GrokAPIError as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 2
        if args.dry_run:
            messages = client.build_question_messages(digest, question=question)
            preview = client.preview_request(messages, temperature=0.2, json_mode=False)
            _write_or_print(json.dumps(preview, ensure_ascii=False, indent=2), args.output)
            return 0

        try:
            answer = client.answer_spatial_question(digest, question)
        except GrokAPIError as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 2
        _write_or_print(answer, args.output)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
