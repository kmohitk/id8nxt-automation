# Inbox triage draft CLI

## Client note

This prototype reads inbox and service-ticket JSON exports and uses local keyword rules and fixed templates to triage messages. It matches only explicit service-ticket IDs. For supported status requests it can draft a reply from the matching ticket facts; unclear, unsupported, sensitive, safety-related, complaint, and cancellation messages are held or routed for a person. It processes all 24 sample emails into a JSON review file. It does not use an AI model, send messages, change tickets, or connect to a live inbox.

The sample data is fictional, with the Aadhaar-like value and phone number redacted. Processing happens locally; the tool makes no network requests and requires no API key. Before using it on real mail, the team would need an inbox and ticket-system connector, stronger classification and evaluation, access controls, monitoring, and a human-review pilot. I would push back on automatically replying to every email by Monday: this sample includes safety concerns, repeat complaints, sensitive data, and messages outside the available ticket export.

## Run the sample

Requires Python 3.10 or newer. No third-party packages, API key, or network access are needed.

```sh
python3 triage.py sample/client-inbox.json --output output/results.json
```

Each run writes both `output/results.json` and a self-contained `output/results.html` with that run's data embedded. All outputs set `approval_required` to `true`. The included `output/sample-results.json` and `output/sample-results.html` are the sample run.

## Review and handoff

1. Open the generated `output/results.html` in a browser. It loads the corresponding CLI results automatically. (The repository's top-level `review.html` remains available for manually loading a JSON file.)
2. Review each proposal in the preloaded page.
3. For each reply proposal, compare its matched ticket facts with the draft, then choose **Approve for handoff** or **Reject**. Hold and route records are shown without a reply proposal.
4. When every proposal has a decision, choose **Export approved handoff**. The downloaded JSON contains approved drafts only, with message IDs, ticket references, facts, reviewer initials (if entered), and decision times.
5. Share that file with the support team through its approved internal channel. Agents use the message ID to find the original email, verify the recipient and current ticket state, then send from the normal support inbox.

The generated page is a self-contained static HTML file with the CLI output embedded. It has no server or network calls and keeps decisions in page memory until the handoff is downloaded; closing or refreshing the page clears unfinished decisions. It does not send customer replies or change tickets. Hosting it is possible, but because the file contains the output data, host it only behind the client's authenticated support service. A production backend can accept the approved handoff JSON after adding authentication and server-side decision logging; the current page does not post data anywhere.

## Output fields

Each JSON record contains the email `message_id`, sanitized subject, explicit ticket references, exact matched ticket IDs and facts, intent and risk flags, recommended action (`draft`, `hold`, or `route`), optional `draft_reply`, approval requirement, decision source, and decision status. `message_id` (such as `m01`) identifies the email; only an explicit `SR-` reference can match a service ticket.

## Tests

```sh
python -m unittest discover -s tests -v
```

Tests use local fake decisions and make no API calls.
