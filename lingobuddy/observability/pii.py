"""COPPA-inspired child PII redaction pipeline for logs, tool payloads, and long-term memory.

Always runs deterministic local regex scrubbing (zero external latency) to redact:
- Emails, phone numbers, street addresses, credit card numbers, SSNs, and API keys
- Child-specific identifying disclosures such as school names (e.g., 'Maplewood Elementary School')

Optionally supplements local scrubbing with Google Cloud DLP when
`LINGOBUDDY_ENABLE_CLOUD_DLP=true`.
"""

from __future__ import annotations

import re
from typing import Any

from lingobuddy.config import LingoBuddySettings, get_settings

_PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "CREDIT_CARD",
        re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
    ),
    (
        "SSN",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    ),
    (
        "EMAIL",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "PHONE",
        re.compile(
            r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)"
        ),
    ),
    (
        "STREET_ADDRESS",
        re.compile(
            r"\b\d{1,5}\s+[A-Za-z0-9.\s]{2,40}\s+"
            r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way)\b\.?",
            re.IGNORECASE,
        ),
    ),
    (
        "SCHOOL_NAME",
        re.compile(
            r"\b[A-Z][A-Za-z'-]+(?:\s+[A-Z][A-Za-z'-]+){0,3}\s+"
            r"(?:Elementary|Primary|Middle|Junior\s+High|High|Prep|Academy)\s+School\b"
        ),
    ),
    (
        "API_KEY",
        re.compile(r"\b(?:AIza[0-9A-Za-z\-_]{35}|sk-[A-Za-z0-9]{20,})\b"),
    ),
]


class ChildPiiRedactor:
    """Actively scrubs child-sensitive PII and credentials before logging or persistence."""

    def __init__(self, settings: LingoBuddySettings | None = None) -> None:
        self._settings = settings or get_settings()
        self._dlp_client: Any = None
        if self._settings.enable_cloud_dlp and self._settings.google_cloud_project:
            try:
                from google.cloud import dlp_v2

                self._dlp_client = dlp_v2.DlpServiceClient()
            except Exception:  # noqa: BLE001
                self._dlp_client = None

    def redact_text(self, text: str) -> tuple[str, list[str]]:
        """Scrub PII tokens from text and return `(redacted_text, detected_types)`."""
        if not text:
            return text, []

        detected: list[str] = []
        scrubbed = text

        for label, pattern in _PII_PATTERNS:
            if pattern.search(scrubbed):
                detected.append(label)
                scrubbed = pattern.sub(f"[REDACTED_{label}]", scrubbed)

        if self._dlp_client and self._settings.google_cloud_project:
            scrubbed, dlp_hits = self._redact_with_cloud_dlp(scrubbed)
            for hit in dlp_hits:
                if hit not in detected:
                    detected.append(hit)

        return scrubbed, detected

    def redact_value(self, value: Any) -> tuple[Any, list[str]]:
        """Recursively redact PII across nested dicts, lists, tuples, and strings."""
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, dict):
            redacted_dict: dict[Any, Any] = {}
            all_hits: list[str] = []
            for k, v in value.items():
                rv, hits = self.redact_value(v)
                redacted_dict[k] = rv
                all_hits.extend(hits)
            return redacted_dict, sorted(set(all_hits))
        if isinstance(value, list):
            redacted_list: list[Any] = []
            all_hits = []
            for item in value:
                ri, hits = self.redact_value(item)
                redacted_list.append(ri)
                all_hits.extend(hits)
            return redacted_list, sorted(set(all_hits))
        if isinstance(value, tuple):
            rv_list, hits = self.redact_value(list(value))
            return tuple(rv_list), hits
        return value, []

    def _redact_with_cloud_dlp(self, text: str) -> tuple[str, list[str]]:
        """Call Google Cloud DLP deidentify_content when explicitly enabled on GCP."""
        try:
            parent = f"projects/{self._settings.google_cloud_project}/locations/global"
            inspect_config = {
                "info_types": [
                    {"name": "EMAIL_ADDRESS"},
                    {"name": "PHONE_NUMBER"},
                    {"name": "CREDIT_CARD_NUMBER"},
                    {"name": "STREET_ADDRESS"},
                    {"name": "PERSON_NAME"},
                ]
            }
            deidentify_config = {
                "info_type_transformations": {
                    "transformations": [
                        {"primitive_transformation": {"replace_with_info_type_config": {}}}
                    ]
                }
            }
            response = self._dlp_client.deidentify_content(
                request={
                    "parent": parent,
                    "deidentify_config": deidentify_config,
                    "inspect_config": inspect_config,
                    "item": {"value": text},
                }
            )
            redacted = response.item.value
            hits = ["CLOUD_DLP"] if redacted != text else []
            return redacted, hits
        except Exception:  # noqa: BLE001
            return text, []
