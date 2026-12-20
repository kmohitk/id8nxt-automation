# Inbox triage draft CLI

## Client note

This prototype reads an inbox JSON export and a service-ticket export, then asks Gemini Helium to classify each message and suggest a reply where the supplied facts support one. Ticket references are extracted and matched locally by exact ID; unmatched messages are not guessed into a ticket. The CLI writes a JSON review file with one record for each email. It does not connect to an inbox, send messages, or change tickets. A person must review every draft.

For this sample, the inbox and ticket data are fictional, and the Aadhaar-like identifier and phone number have been redacted. The CLI sends sanitized message text and any exact ticket match to Gemini. Under Google's [unpaid Gemini API terms](https://ai.google.dev/gemini-api/terms), submitted prompts and responses can be used to improve Google products, and human reviewers may process them. Do not run real customer messages through the unpaid tier. Before handling real mail, the team would need an approved data-processing arrangement, a paid or otherwise approved API tier, a live inbox and ticket connector, access controls, operational monitoring, and a measured human-review pilot. I would push back on automatically replying to every email by Monday: this sample has safety concerns, repeat complaints, sensitive data, and messages unrelated to service tickets.

## Run the sample

Requires Python 3.10 or newer. To run the local preview without a key or API quota:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Run the clearly labeled offline preview. It uses conservative local rules and fixed templates, makes no Gemini requests, and is not model-generated:

```sh
python triage.py sample/client-inbox.json --offline-preview --output output/sample-results.json
```

To use Gemini Helium, install the SDK requirements above, set `GEMINI_API_KEY` from a trusted local secret store or your private key file, then run:

```sh
python triage.py sample/client-inbox.json --output output/results.json
```

The Gemini mode makes one stateless request per email. If a request fails or returns invalid JSON, that message is held for review and the CLI skips further model calls for the batch; it still writes a record for every remaining message. All drafts require human approval. The included `output/sample-results.json` was generated in offline preview mode. The previous Hydrogen integration returned an SDK `ServerError` on the sample run and a `ReadTimeout` on a minimal diagnostic request. A minimal Helium request succeeded with the supplied key, but the first structured inbox request returned HTTP 503, so the fixture output remains the offline preview. Google has attributed recent Hydrogen 503s to temporary service overload ([Google AI Developers Forum](https://discuss.ai.google.dev/t/gemini-4-hydrogen-persistent-http-503-and-internalservererror-across-two-independent-google-accounts/210835)).

Google documents Helium’s API model ID as `gemini-helium` and currently limits availability to verified enterprise customers in select regions. Confirm that the key’s project is eligible before using Gemini mode; a free-tier key may not have access even though the pricing page lists free-tier token pricing. [Gemini Helium model details](https://docs.cloud.google.com/gemini/platform/models/gemini/helium), [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing).

## Output fields

Each JSON record contains the email `message_id`, sanitized subject, explicitly present ticket references, exact matched ticket IDs and facts, intent and risk flags, recommended action (`draft`, `hold`, or `route`), optional `draft_reply`, approval requirement, and model status. `message_id` (such as `m01`) identifies the email; only an explicit `SR-` reference can match a service ticket.

## Tests

```sh
python -m unittest discover -s tests -v
```

Tests use a fake model response and do not require a Gemini key or make API calls.
