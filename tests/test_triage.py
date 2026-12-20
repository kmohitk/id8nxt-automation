import json
import unittest
from pathlib import Path

from triage import MODEL_ID, offline_preview_classifier, process_inbox


ROOT = Path(__file__).resolve().parents[1]


class TriageTests(unittest.TestCase):
    def setUp(self):
        self.assertEqual(MODEL_ID, "gemini-helium")
        self.data = json.loads((ROOT / "sample" / "client-inbox.json").read_text(encoding="utf-8"))
        # Reinsert fictional values only in memory so the redaction path itself is tested.
        by_id = {message["id"]: message for message in self.data["inbox"]}
        by_id["m08"]["body"] = by_id["m08"]["body"].replace("[REDACTED_ID]", "4521 8890 1234")
        by_id["m03"]["body"] = by_id["m03"]["body"].replace("[REDACTED_PHONE]", "+91 90000 11223")

    def test_full_fixture_exact_matching_and_sensitive_redaction(self):
        seen_inputs = []

        def fake_model(model_input):
            seen_inputs.append(model_input)
            if model_input["email"]["subject"] == "Status of my service request":
                reply = "Ticket SR-99999 is scheduled."
            else:
                reply = "Your ticket is scheduled based on the supplied export."
            return {
                "intent": "service_status",
                "risk_flags": [],
                "action": "draft",
                "draft_reply": reply,
            }

        results = process_inbox(self.data, fake_model)
        self.assertEqual(len(results), 24)
        self.assertEqual(len({result["message_id"] for result in results}), 24)
        by_id = {result["message_id"]: result for result in results}
        self.assertEqual(by_id["m05"]["matched_ticket_ids"], ["SR-40087"])
        self.assertEqual(by_id["m05"]["action"], "hold")
        self.assertIn("unmatched_ticket_id_in_draft", by_id["m05"]["risk_flags"])
        self.assertIsNone(by_id["m05"]["draft_reply"])
        self.assertEqual(by_id["m14"]["explicit_ticket_references"], [])
        self.assertEqual(by_id["m14"]["matched_ticket_ids"], [])
        self.assertEqual(by_id["m08"]["action"], "hold")
        self.assertTrue(all(result["approval_required"] for result in results))

        serialized = json.dumps(results) + json.dumps(seen_inputs)
        self.assertNotIn("4521 8890 1234", serialized)
        self.assertNotIn("90000 11223", serialized)
        self.assertIn("[REDACTED_ID]", json.dumps(seen_inputs))
        self.assertIn("[REDACTED_PHONE]", json.dumps(seen_inputs))
        for result in results:
            self.assertTrue(set(result["matched_ticket_ids"]).issubset(
                {ticket["ticket"] for ticket in self.data["open_tickets_export"]["tickets"]}
            ))

        preview = process_inbox(self.data, offline_preview_classifier)
        preview_by_id = {result["message_id"]: result for result in preview}
        self.assertEqual(len(preview), 24)
        self.assertEqual(preview_by_id["m05"]["action"], "draft")
        self.assertIn("2026-12-12", preview_by_id["m05"]["draft_reply"])
        self.assertEqual(preview_by_id["m14"]["action"], "hold")
        self.assertTrue(all(result["approval_required"] for result in preview))

    def test_invalid_or_unavailable_model_still_emits_review_records(self):
        for failing_classifier in (
            lambda _: {"intent": "missing required fields"},
            lambda _: (_ for _ in ()).throw(TimeoutError("simulated API timeout")),
        ):
            results = process_inbox(self.data, failing_classifier)
            self.assertEqual(len(results), 24)
            self.assertTrue(all(result["action"] == "hold" for result in results))
            self.assertTrue(all(result["approval_required"] for result in results))
            self.assertEqual(results[0]["model_status"], "model_error")
            self.assertTrue(all(result["model_status"] == "skipped_after_model_failure" for result in results[1:]))
            self.assertTrue(all(result["draft_reply"] is None for result in results))


if __name__ == "__main__":
    unittest.main()
