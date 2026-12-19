"""Compliance mode lockdown and Markdown compliance report generation."""

from __future__ import annotations

from datetime import UTC, datetime

OUTBOUND_FEATURES = ["web_page_reader", "cloud_sync", "web_search", "update_check"]

OUTBOUND_REASONS = {
    "web_page_reader": "Outbound HTTP/browser fetches to external URLs are disabled.",
    "web_search": "The agent's web search tool is disabled.",
    "update_check": "The check for a new version at startup is disabled.",
    "cloud_sync": "Automatic vault synchronization to Git or cloud folders is disabled.",
}


def is_enabled(sm) -> bool:
    if sm is None:
        return False
    val = sm.get("compliance_mode", False)
    return val if isinstance(val, bool) else False


def enable(sm) -> None:
    if sm is None:
        return
    sm.set("compliance_mode", True)
    sm.set("audit_log_enabled", True)
    sm.set("sync_enabled", False)


def disable(sm) -> None:
    if sm is None:
        return
    sm.set("compliance_mode", False)


def generate_report(sm, audit_log) -> str:
    """Build a Markdown compliance report summarizing state and audit log coverage."""
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    comp_on = is_enabled(sm)
    entries = []
    stats = {}
    if audit_log is not None:
        try:
            if hasattr(audit_log, "stats"):
                stats = audit_log.stats() or {}
            if hasattr(audit_log, "read_entries"):
                entries = audit_log.read_entries(limit=10000) or []
        except Exception:
            pass

    total_entries = stats.get("total", len(entries))
    dates = [e.get("ts", "")[:19] for e in entries if e.get("ts")]
    date_range = f"{min(dates)} to {max(dates)}" if dates else "No entries recorded"

    lines = [
        "# MiniKeep Compliance Report",
        "",
        f"- **Generated:** {now}",
        f"- **Compliance Mode:** {'ON (Strict Local Lockdown)' if comp_on else 'OFF'}",
        f"- **Audit Entries:** {total_entries}",
        f"- **Date Range:** {date_range}",
        "- **Retention Note:** Audit records are stored append-only locally at `~/.nexus/audit.jsonl`.",
        "",
        "## Outbound Features",
        "",
    ]
    for feat in OUTBOUND_FEATURES:
        reason = OUTBOUND_REASONS.get(feat, "Disabled under compliance mode.")
        state = "DISABLED" if comp_on else "Allowed"
        lines.append(f"- `{feat}`: **{state}** — {reason}")
    lines.append("")
    return "\n".join(lines)
