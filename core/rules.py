"""Whitelist rule matching, quiet hours evaluation, and one-shot watch expiration."""

from __future__ import annotations

import datetime
import time
from typing import Any


def _split_terms(raw: str) -> list[str]:
    """Split comma/semicolon-separated terms into normalized lowercase tokens."""
    parts = [p.strip().lower() for p in raw.replace(";", ",").split(",")]
    return [p for p in parts if p]


def _match_sender(pattern_raw: str, sender_email: str, sender_name: str) -> bool:
    """Match sender email/name against comma-separated patterns (e.g. '@subu.edu.tr, hr@x.com')."""
    patterns = _split_terms(pattern_raw)
    if not patterns:
        return True
    hay_email = sender_email.lower()
    hay_name = sender_name.lower()
    for pat in patterns:
        clean = pat.lstrip("*")
        if clean.startswith("@"):
            if hay_email.endswith(clean) or clean in hay_email:
                return True
        elif clean in hay_email or clean in hay_name:
            return True
    return False


def match_rules(
    rules: list[dict[str, Any]],
    sender_name: str,
    sender_email: str,
    subject: str,
    snippet: str = "",
    now_ts: float | None = None,
) -> dict[str, Any] | None:
    """
    Evaluate enabled, non-expired rules against an email message.
    Critical rules are prioritized first. Returns the first matching rule or None.
    """
    now = now_ts if now_ts is not None else time.time()
    searchable = f"{subject} {snippet}".lower()

    ordered = sorted(
        rules,
        key=lambda r: (0 if r.get("priority") == "critical" else 1, int(r.get("id") or 0)),
    )

    for rule in ordered:
        if not rule.get("enabled"):
            continue
        exp = rule.get("expires_at")
        if exp is not None and now > float(exp):
            continue

        sender_pat = (rule.get("sender_pattern") or "").strip()
        subj_kw = (rule.get("subject_keywords") or "").strip()
        if not sender_pat and not subj_kw:
            continue

        if sender_pat and not _match_sender(sender_pat, sender_email, sender_name):
            continue

        includes = _split_terms(subj_kw)
        if includes and not any(kw in searchable for kw in includes):
            continue

        excludes = _split_terms(rule.get("exclude_keywords") or "")
        if excludes and any(ex in searchable or ex in sender_email.lower() for ex in excludes):
            continue

        return rule

    return None


def is_quiet_hours(settings: dict[str, Any], now_dt: datetime.datetime | None = None) -> bool:
    """Return True if current local time falls within configured quiet hours."""
    if not settings.get("quiet_enabled"):
        return False
    dt = now_dt or datetime.datetime.now()
    try:
        sh, sm = [int(x) for x in str(settings.get("quiet_start", "23:00")).split(":")]
        eh, em = [int(x) for x in str(settings.get("quiet_end", "08:00")).split(":")]
    except ValueError:
        return False

    cur_min = dt.hour * 60 + dt.minute
    start_min = sh * 60 + sm
    end_min = eh * 60 + em

    if start_min <= end_min:
        return start_min <= cur_min < end_min
    return cur_min >= start_min or cur_min < end_min
