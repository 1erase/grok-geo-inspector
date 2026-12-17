"""Minimal, zero-dependency client for xAI Grok Chat Completions API (https://api.x.ai/v1)."""

from __future__ import annotations

import json
import os
import urllib.error
from urllib.parse import urlsplit
import urllib.request
from typing import Any

DEFAULT_BASE_URL = "https://api.x.ai/v1"
DEFAULT_MODEL = "grok-3-mini"


class GrokAPIError(RuntimeError):
    """Raised when xAI Grok API credentials are missing or the HTTP call fails."""


class GrokClient:
    """Thin HTTP client targeting xAI's OpenAI-compatible `/v1/chat/completions` endpoint."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str = DEFAULT_MODEL,
        timeout: int = 60,
    ) -> None:
        self.api_key = (api_key or os.environ.get("XAI_API_KEY", "")).strip()
        raw = os.environ.get("XAI_BASE_URL", DEFAULT_BASE_URL) if base_url is None else base_url
        self.base_url = raw.strip().rstrip("/")
        try:
            parts = urlsplit(self.base_url)
            valid = (
                parts.scheme in ("https", "http")
                and parts.hostname
                and parts.port != 0
                and parts.username is None
                and "?" not in self.base_url and "#" not in self.base_url
                and not any(c.isspace() for c in self.base_url)
            )
        except ValueError:
            valid = False
        if not valid:
            raise GrokAPIError("Invalid XAI_BASE_URL. Use a base URL without credentials, query or fragment.")
        self.model = model
        self.timeout = timeout

    def build_payload(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def preview_request(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> dict[str, Any]:
        """Return a sanitized outbound HTTP request preview (never exposes Authorization headers or API keys)."""
        return {
            "endpoint": f"{self.base_url}/chat/completions",
            "headers_sent": {
                "Content-Type": "application/json",
                "Authorization": "<redacted: Bearer $XAI_API_KEY>",
                "User-Agent": "grok-geo-inspector/0.2.0",
            },
            "payload": self.build_payload(messages, temperature=temperature, json_mode=json_mode),
        }

    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> str:
        if not self.api_key:
            raise GrokAPIError(
                "XAI_API_KEY is not set. Export XAI_API_KEY from https://console.x.ai "
                "or run with --offline / --preview / --dry-run for local QA without network calls."
            )

        endpoint = f"{self.base_url}/chat/completions"
        payload = self.build_payload(messages, temperature=temperature, json_mode=json_mode)

        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "grok-geo-inspector/0.2.0",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise GrokAPIError(f"xAI API returned HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise GrokAPIError(f"Network error contacting xAI API ({endpoint}): {exc.reason}") from exc

        try:
            return str(body["choices"][0]["message"]["content"]).strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise GrokAPIError(f"Unexpected xAI API response structure: {body!r}") from exc

    @staticmethod
    def build_audit_messages(digest: dict[str, Any], as_json: bool = False) -> list[dict[str, str]]:
        system_prompt = (
            "You are a senior GIS, remote-sensing (stereo DSM/nDSM), and 3D city modeling QA engineer. "
            "Given a deterministic GeoJSON spatial audit digest, diagnose root causes of anomalies "
            "(e.g., vegetation canopy false positives, unclosed polygon rings, height-to-floor conflicts, missing heights) "
            "and provide concrete, prioritized remediation steps suitable for QGIS, PostGIS, or Python pipelines. "
            "Note that floors_source='estimated' means floor count was derived from height_m rather than independently surveyed. "
            "Never fabricate feature IDs or numbers not present in the digest."
        )
        if as_json:
            system_prompt += (
                " Return valid JSON with keys: summary, risk_level (low|medium|high), "
                "prioritized_fixes (array of {feature_id, issue_code, diagnosis, action}), "
                "and pipeline_recommendations (array of strings)."
            )

        user_prompt = (
            "Review this GeoJSON building dataset audit digest and produce a concise, actionable QA report:\n"
            + json.dumps(digest, ensure_ascii=False, indent=2)
        )
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    @staticmethod
    def build_question_messages(digest: dict[str, Any], question: str) -> list[dict[str, str]]:
        system_prompt = (
            "You are a GIS spatial data analyst powered by xAI Grok. "
            "Answer the user's question strictly using the provided GeoJSON audit digest. "
            "Cite exact feature_id, area_m2, height_m, floors, and compactness values where relevant. "
            "If a requested building is absent from the digest, state clearly that it is absent instead of guessing."
        )
        user_prompt = (
            f"Dataset Digest:\n{json.dumps(digest, ensure_ascii=False, indent=2)}\n\n"
            f"Question: {question}"
        )
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    def analyze_spatial_audit(self, digest: dict[str, Any], as_json: bool = False) -> str:
        messages = self.build_audit_messages(digest, as_json=as_json)
        return self.chat(messages=messages, temperature=0.15, json_mode=as_json)

    def answer_spatial_question(self, digest: dict[str, Any], question: str) -> str:
        messages = self.build_question_messages(digest, question=question)
        return self.chat(messages=messages, temperature=0.2, json_mode=False)
