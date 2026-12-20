# Inbox triage draft CLI

## Client note

This prototype reads inbox and service-ticket JSON exports and uses local keyword rules and fixed templates to triage messages. It matches only explicit service-ticket IDs. For supported status requests it can draft a reply from the matching ticket facts; unclear, unsupported, sensitive, safety-related, complaint, and cancellation messages are held or routed for a person. It processes all 24 sample emails into a JSON review file. It does not use an AI model, send messages, change tickets, or connect to a live inbox.

The sample data is fictional, with the Aadhaar-like value and phone number redacted. Processing happens locally; the tool makes no network requests and requires no API key. Before using it on real mail, the team would need an inbox and ticket-system connector, stronger classification and evaluation, access controls, monitoring, and a human-review pilot. I would push back on automatically replying to every email by Monday: this sample includes safety concerns, repeat complaints, sensitive data, and messages outside the available ticket export.

## Run the sample

Requires Python 3.10 or newer. No third-party packages, API key, or network access are needed.

```sh
python3 triage.py sample/client-inbox.json --output output/results.json
```

All outputs set `approval_required` to `true`. The included `output/sample-results.json` is the result for the sample inbox.

## Output fields

Each JSON record contains the email `message_id`, sanitized subject, explicit ticket references, exact matched ticket IDs and facts, intent and risk flags, recommended action (`draft`, `hold`, or `route`), optional `draft_reply`, approval requirement, decision source, and decision status. `message_id` (such as `m01`) identifies the email; only an explicit `SR-` reference can match a service ticket.

## Tests

```sh
python -m unittest discover -s tests -v
```

Tests use local fake decisions and make no API calls.
