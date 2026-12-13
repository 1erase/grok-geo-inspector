"""Minimal, zero-dependency client for xAI Grok Chat Completions API (https://api.x.ai/v1)."""

from __future__ import annotations

import json
import os
import urllib.error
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
        self.base_url = (base_url or os.environ.get("XAI_BASE_URL", DEFAULT_BASE_URL)).rstrip("/")
        self.model = model
        self.timeout = timeout

    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> str:
        if not self.api_key:
            raise GrokAPIError(
                "XAI_API_KEY is not set. Export XAI_API_KEY from https://console.x.ai "
                "or run with --offline for deterministic local QA only."
            )

        endpoint = f"{self.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "grok-geo-inspector/0.1.0",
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

    def analyze_spatial_audit(self, digest: dict[str, Any], as_json: bool = False) -> str:
        system_prompt = (
            "You are a senior GIS, remote-sensing (GF-7 stereo DSM/nDSM), and 3D city modeling QA engineer. "
            "Given a deterministic GeoJSON spatial audit digest, diagnose root causes of anomalies "
            "(e.g., vegetation canopy false positives, unclosed polygon rings, height-to-floor conflicts, missing heights) "
            "and provide concrete, prioritized remediation steps suitable for QGIS, PostGIS, or Python pipelines. "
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
        return self.chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.15,
            json_mode=as_json,
        )

    def answer_spatial_question(self, digest: dict[str, Any], question: str) -> str:
        system_prompt = (
            "You are a GIS spatial data analyst powered by xAI Grok. "
            "Answer the user's question strictly using the provided GeoJSON audit digest. "
            "Cite exact feature_id, area_m2, height_m, and compactness values where relevant."
        )
        user_prompt = (
            f"Dataset Digest:\n{json.dumps(digest, ensure_ascii=False, indent=2)}\n\n"
            f"Question: {question}"
        )
        return self.chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            json_mode=False,
        )
