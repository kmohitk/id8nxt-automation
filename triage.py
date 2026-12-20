#!/usr/bin/env python3
"""Draft human-reviewed support responses from an inbox and ticket export."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

MESSAGE_ID_RE = re.compile(r"(?<![A-Z0-9])SR-\d{5}(?!\d)", re.IGNORECASE)
AADHAAR_RE = re.compile(r"(?<!\d)(?:\d{4}[ -]?){2}\d{4}(?!\d)")
INDIA_PHONE_RE = re.compile(r"(?<!\w)(?:\+?91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\w)")

# Conservative deterministic overrides hold high-impact cases for staff review.
OVERRIDE_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("sensitive_data", re.compile(r"aadhaar|\b\d{4}[ -]\d{4}[ -]\d{4}\b", re.I), "hold"),
    ("safety_concern", re.compile(r"burning smell|smell of burning|smoke|spark|electric shock|fire", re.I), "hold"),
    ("serious_complaint", re.compile(r"consumer forum|third visit|rude|asked for.{0,30}cash|extra in cash", re.I), "hold"),
    ("cancellation", re.compile(r"\bcancel\b", re.I), "hold"),
)


def redact_sensitive(text: str) -> str:
    """Redact Aadhaar-like 12-digit values and Indian phone numbers."""
    text = AADHAAR_RE.sub("[REDACTED_ID]", text)
    return INDIA_PHONE_RE.sub("[REDACTED_PHONE]", text)


def ticket_references(message: dict[str, Any], known_ids: set[str]) -> list[str]:
    """Return only explicit, exact references present in the export."""
    text = f"{message.get('subject', '')}\n{message.get('body', '')}"
    found = {match.upper() for match in MESSAGE_ID_RE.findall(text)}
    return sorted(found.intersection(known_ids))


def validate_decision(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Decision must be an object")
    expected = {"intent", "risk_flags", "action", "draft_reply"}
    if set(value) != expected:
        raise ValueError("Decision has missing or unexpected fields")
    if not isinstance(value["intent"], str) or not value["intent"].strip():
        raise ValueError("intent must be a non-empty string")
    if not isinstance(value["risk_flags"], list) or any(not isinstance(x, str) for x in value["risk_flags"]):
        raise ValueError("risk_flags must be a list of strings")
    if value["action"] not in {"draft", "hold", "route"}:
        raise ValueError("action must be draft, hold, or route")
    draft = value["draft_reply"]
    if draft is not None and (not isinstance(draft, str) or not draft.strip()):
        raise ValueError("draft_reply must be null or a non-empty string")
    if value["action"] == "draft" and draft is None:
        raise ValueError("draft action requires a reply")
    if value["action"] != "draft" and draft is not None:
        raise ValueError("hold/route actions must not include a reply")
    return value


def local_override(message_body: str) -> tuple[str, str] | None:
    for flag, pattern, action in OVERRIDE_PATTERNS:
        if pattern.search(message_body):
            return flag, action
    return None


def local_rules_classifier(model_input: dict[str, Any]) -> dict[str, Any]:
    """Apply local keyword rules and fixed templates; no model or network."""
    subject = model_input["email"]["subject"]
    body = model_input["email"]["body"]
    text = f"{subject}\n{body}"
    matched = model_input["matched_tickets"]
    lower = text.lower()

    if re.search(r"invoice|payment reminder", lower):
        return {"intent": "vendor_invoice", "risk_flags": [], "action": "route", "draft_reply": None}
    if re.search(r"partnership|platform used by|brands", lower):
        return {"intent": "sales_pitch", "risk_flags": [], "action": "route", "draft_reply": None}
    if re.search(r"installation|install", lower):
        return {"intent": "installation_booking", "risk_flags": [], "action": "route", "draft_reply": None}
    if re.search(r"refund|returned", lower):
        return {"intent": "refund_status", "risk_flags": ["refund_system_not_available"], "action": "hold", "draft_reply": None}

    asks_status = bool(re.search(r"status|when|date|scheduled|confirm|kab|hoga|batao|technician", lower))
    if asks_status and not matched:
        return {"intent": "service_status", "risk_flags": ["no_exact_ticket_match"], "action": "hold", "draft_reply": None}
    if not matched:
        return {"intent": "other_support_request", "risk_flags": ["no_exact_ticket_match"], "action": "hold", "draft_reply": None}
    if len(matched) != 1:
        return {"intent": "ambiguous_ticket_reference", "risk_flags": ["multiple_ticket_matches"], "action": "hold", "draft_reply": None}

    ticket = matched[0]
    if ticket.get("status") != "scheduled" or not ticket.get("visit_date") or not ticket.get("slot"):
        return {"intent": "service_status", "risk_flags": ["schedule_not_confirmed_in_export"], "action": "hold", "draft_reply": None}
    if re.search(r"following up|still nobody|third mail|took the day off|disappointed|nobody has called", lower):
        return {"intent": "service_follow_up", "risk_flags": ["customer_follow_up"], "action": "hold", "draft_reply": None}

    visit_date = ticket["visit_date"]
    slot = ticket["slot"].replace("-", "–")
    ticket_id = ticket["ticket"]
    if re.search(r"kab|hoga|batao|bhaiya|rahe hain", lower):
        draft = (f"Export ke mutabik, {ticket_id} ki visit {visit_date}, {slot} ke liye scheduled hai. "
                 "Is export mein live technician ETA ki pushti nahin hai.")
    else:
        draft = (f"The ticket export lists {ticket_id} as scheduled for {visit_date}, {slot}. "
                 "It does not include a live technician ETA.")
    return {"intent": "service_status", "risk_flags": [], "action": "draft", "draft_reply": draft}


def process_inbox(
    data: dict[str, Any],
    decide: Callable[[dict[str, Any]], dict[str, Any]] = local_rules_classifier,
    on_result: Callable[[int, int, dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    tickets = data.get("open_tickets_export", {}).get("tickets", [])
    ticket_map = {str(ticket["ticket"]).upper(): ticket for ticket in tickets if "ticket" in ticket}
    known_ids = set(ticket_map)
    results: list[dict[str, Any]] = []
    messages = data.get("inbox", [])
    for position, message in enumerate(messages, start=1):
        msg_id = str(message.get("id", ""))
        refs = ticket_references(message, known_ids)
        safe_subject = redact_sensitive(str(message.get("subject", "")))
        safe_body = redact_sensitive(str(message.get("body", "")))
        matched_tickets = [ticket_map[ticket_id] for ticket_id in refs]
        model_input = {
            "email": {"subject": safe_subject, "body": safe_body},
            "matched_tickets": matched_tickets,
        }
        try:
            interpretation = validate_decision(decide(model_input))
            status = "ok"
            error = None
        except Exception as exc:
            interpretation = {
                "intent": "local_rules_error",
                "risk_flags": ["decision_error"],
                "action": "hold",
                "draft_reply": None,
            }
            status = "rules_error"
            error = type(exc).__name__

        override = local_override(str(message.get("body", "")))
        if override:
            flag, forced_action = override
            interpretation["risk_flags"] = sorted(set(interpretation["risk_flags"] + [flag]))
            interpretation["action"] = forced_action
            interpretation["draft_reply"] = None

        draft_ticket_ids = {
            ticket_id.upper()
            for ticket_id in MESSAGE_ID_RE.findall(interpretation["draft_reply"] or "")
        }
        if not draft_ticket_ids.issubset(set(refs)):
            interpretation["action"] = "hold"
            interpretation["draft_reply"] = None
            interpretation["risk_flags"] = sorted(
                set(interpretation["risk_flags"] + ["unmatched_ticket_id_in_draft"])
            )

        if not refs and interpretation["action"] == "draft":
            # No ticket match means a draft must not imply ticket-specific facts.
            interpretation["action"] = "hold"
            interpretation["draft_reply"] = None
            interpretation["risk_flags"] = sorted(set(interpretation["risk_flags"] + ["no_exact_ticket_match"]))

        results.append({
            "message_id": msg_id,
            "subject": safe_subject,
            "explicit_ticket_references": sorted({m.upper() for m in MESSAGE_ID_RE.findall(f"{safe_subject}\n{safe_body}")}),
            "matched_ticket_ids": refs,
            "ticket_facts": matched_tickets,
            "intent": interpretation["intent"],
            "risk_flags": interpretation["risk_flags"],
            "action": interpretation["action"],
            "draft_reply": interpretation["draft_reply"],
            "approval_required": True,
            "decision_source": "local_rules",
            "decision_status": status,
            **({"error_type": error} if error else {}),
        })
        if on_result:
            on_result(position, len(messages), results[-1])
    return results


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as source:
        value = json.load(source)
    if not isinstance(value, dict) or not isinstance(value.get("inbox"), list):
        raise ValueError("Input must be an object containing an inbox array")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Inbox and ticket export JSON")
    parser.add_argument("-o", "--output", type=Path, default=Path("output/results.json"))
    args = parser.parse_args(argv)
    try:
        def progress(position: int, total: int, result: dict[str, Any]) -> None:
            print(f"Processed {position}/{total}: {result['message_id']} ({result['decision_status']})", file=sys.stderr)

        results = process_inbox(load_json(args.input), local_rules_classifier, progress)
        html_template_path = Path(__file__).with_name("review.html")
        html_template = html_template_path.read_text(encoding="utf-8")
        placeholder = "<!-- TRIAGE_DATA_PLACEHOLDER -->"
        if placeholder not in html_template:
            raise ValueError(f"Review template is missing its data placeholder: {html_template_path}")
        embedded = json.dumps(
            {"source_file": args.input.name, "records": results},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        embedded = (embedded.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
                    .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
        data_script = f'<script id="triage-data" type="application/json">{embedded}</script>'
        generated_html = html_template.replace(placeholder, data_script, 1)
        html_output = args.output.with_suffix(".html")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        html_output.write_text(generated_html, encoding="utf-8")
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"triage failed: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {len(results)} triage records to {args.output} and {html_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
