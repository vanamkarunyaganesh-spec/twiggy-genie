# Twiggy Genie

[Order in Genie](https://twiggy-genie-55lk.onrender.com) · [API reference](https://twiggy-genie-55lk.onrender.com/docs) · [Architecture](ARCHITECTURE.md) · [Measured results](evals/results.json)

A simulated food-ordering service for 120 restaurants and 3,000 dishes in six Indian cities. The web agent and external MCP clients use the same eight tool implementations. No payment, real delivery or phone number is needed. The free server may take time to wake.

## Try it

1. Choose a city, set food preferences and optionally create an account. A guest session gets an isolated cart. Use fictitious details for this demo.
2. Set Bengaluru and try “Get me a masala dosa”, then “yes but make it two”. Check the new preview. Only a separate “yes” should place it.
3. Try “track order” or “cancel my order” while the order is still PLACED or ACCEPTED. Open Ask Genie to see the tool trace, cart and status updates.
4. Try “something nice”. Genie should ask a question. Use “reset” to clear chat filters between independent requests. The saved profile and cart stay intact.

## Connect over MCP

Use Streamable HTTP at `https://twiggy-genie-55lk.onrender.com/mcp`. In a POSIX shell with Python 3 and curl, create a fresh test user. Each call to the token endpoint creates a different account.

```sh
BASE=https://twiggy-genie-55lk.onrender.com
TOKEN=$(curl -fsS "$BASE/api/eval/token" \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}' \
  | python -c 'import json,sys; print(json.load(sys.stdin)["token"])')
curl -fsS -H "Authorization: Bearer $TOKEN" "$BASE/api/profile"
npx -y @modelcontextprotocol/inspector@2.20.0 --cli "$BASE/mcp" \
  --transport http --header "Authorization: Bearer $TOKEN" --method tools/list
```

The token endpoint responds with `{"token":"..."}`. Use the value privately as the API key in a client configured to send an Authorization bearer header. Tokens expire in seven days. Keep using the same token across all calls for one task. A browser GET without credentials is expected to fail. The service uses bearer authentication and does not implement OAuth discovery.

| Tool | Example input | Effect |
|---|---|---|
| search_restaurants | `{"query":"dosa","max_price":400}` | Eligible options, ETA and filters |
| get_menu | `{"restaurant_id":"R001"}` | All 25 dishes with eligibility |
| add_to_cart | `{"dish_id":"D0001","quantity":1,"max_total":400}` | Add, or set quantity with mode set. Set zero to remove |
| view_cart | `{}` | Current basket and total |
| preview_order | `{"max_total":400}` | Five-minute checkout ID and exact summary |
| place_order | `{"confirmation_id":"<from preview>"}` | Requires approval. See the high-value rule below |
| track_order | `{"order_id":"<from placement>"}` | Current stage |
| cancel_order | `{"order_id":"<from placement>"}` | Cancel early in the simulator |

Always show the preview and wait for explicit approval. Above ₹2,000 the first placement attempt returns HIGH_VALUE_CONFIRMATION_REQUIRED. Ask again and only then retry the same ID with `confirm_high_value: true`. An external client must obtain actual consent. A server can enforce the sequence but cannot verify what a human told another assistant.

The profile budget is a search default. An explicit total cap is binding. External tools must pass `max_total` to add and preview and carry `exclude_allergens` through search, add and preview. The server always checks the profile independently. The external MCP endpoint cannot infer restrictions a client never sends.

## Run locally

Use Python 3.12 and Node 24. Copy `.env.example` to `.env` and set a Gemini or Groq key for AI requests. Manual ordering works without keys. Keep the default SQLite database for a local demo.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m app.seed
(cd web && npm ci && npm run build)
python -m uvicorn app.main:app --port 8000
```

On Windows use `.venv\\Scripts\\Activate.ps1` for activation. Visit [localhost](http://127.0.0.1:8000). For separate Vite development use `npm run dev` in web with the API on port 8000.

For Render choose the Docker runtime, set DATABASE_URL to a seeded Postgres database and add at least one model key. The Dockerfile builds assets, runs as a non-root user and binds to PORT. Check /health for process readiness and /api/restaurants?city=Bengaluru for the database. Run `python -m app.seed` against a new database once. For an existing pre-challenge PostgreSQL installation apply [the additive migration](migrations/001_high_value.sql) before rollout. The seed only inserts missing IDs.

## Verification

```sh
python -m pytest -q
ruff check .
ruff format --check .
(cd web && npm test && npm run build)
```

Build the UI before pytest for asset checks. Tests use temporary databases, a controlled provider fixture for chat and real MCP SDK sessions over HTTP. No model credits are needed for the test suite.

## Live evaluation on 21 December 2026

Groq served openai/gpt-oss-120b on Render at [131bdb5](https://github.com/vanamkarunyaganesh-spec/twiggy-genie/commit/131bdb5). The harness sent a fresh profile per request, followed previews with explicit approvals, and compared the resulting records with Neon. Task latency covers chat turns including confirmations, excluding account creation and the subsequent SQL audit. Tool counts include all MCP calls in the task.

| Set | Success | Measured violations | Mean calls | Mean ms | p50 / p95 ms | Input / output tokens | Estimated list USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| Official | 32/40 (80%) | 0 | 3.52 | 1398.5 | 1351.5 / 2129 | 27099 / 3853 | 0.01168 |
| New paraphrases including Hinglish | 9/10 (90%) | 0 | 4.00 | 1356.2 | 1411.5 / 1633 | 6811 / 915 | 0.00290 |
| Combined | 41/50 (82%) | 0 | 3.62 | 1390 | 1380.5 / 2129 | 33910 / 4768 | 0.01458 |

Estimates use [Groq’s model card](https://console.groq.com/docs/model/openai/gpt-oss-120b) at $0.33 input and $0.71 output per million uncached tokens. Actual billing was not independently available and is recorded as null. Zero measured violations only describes the checks in [the scorer](evals/run.py). The human's approval is simulated by the harness.

- IDs 5, 15, 20, 29 and 34 requested unavailable dishes in their cities. All five remain failures. The app offered alternatives without adding them. The high-value case is also tested separately with a real catalogue item.
- IDs 2 and 21 treated generic meal descriptions too literally. IDs 4 and 44 should have asked a question. Subsequent changes separate meal descriptors from dish names and catch vague requests before inference. The table retains the original results.
- During the initial live run the app also checked opening hours. AccioJob later clarified that only is_open affects eligibility, at any hour. The deployed rule now follows that clarification. The 35/40 [offline rule baseline](evals/offline-baseline.json) used no model and is separate from the live evaluation.

### Reproduce

Run the app and scorer with the same DATABASE_URL on a database you control. The first command consumes model quota and creates simulated accounts and orders. The second reads the DB and produces results. Use a fresh private directory per revision. A rerun with the same directory resumes missing cases. Do not publish the private traces.

```sh
python -m evals.live http://127.0.0.1:8000 .eval-private --spacing 8
python -m evals.run .eval-private --revision "$(git rev-parse --short HEAD)" --output evals/results.json
```

Use the deployed base URL instead of localhost to test your deployment with its own matching Postgres credentials. Supply `--actual-usd` only with a verified bill. Real provider outputs and latency vary.

### Targeted checks after the full run

The later fixes were checked separately. On 8dda639, cases 2 and 21 reached a valid preview and simulated placement, and case 44 asked a question. Case 4 hit a provider HTTP 400. On 666be34 the server handled “something nice” before inference, asked one question and responded to another vague message with a concrete example. These checks do not replace the original 50-case result.

The deployed service was also tested with MCP Inspector's CLI and the official Python SDK. All eight tools were exercised over HTTPS. A first high-value attempt with the flag already true was blocked, the second succeeded, and replay was rejected. A Claude custom connector completed connection with a dedicated demo token. No order was sent from a Claude chat.
