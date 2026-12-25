# Twiggy Genie

[Order in Genie](https://twiggy-genie-pi-ochre.vercel.app) · [API reference](https://twiggy-genie-55lk.onrender.com/docs) · [Architecture](ARCHITECTURE.md) · [Measured results](evals/results.json)

A simulated food-ordering service for 120 restaurants and 3,000 dishes in six Indian cities. The web agent and external MCP clients use the same eight tool implementations. No payment, real delivery or phone number is needed. The free server may take time to wake.

## Try it

1. Choose a city, set food preferences and optionally create an account. A guest session gets an isolated cart. Use fictitious details for this demo.
2. Set Bengaluru and try “Get me a masala dosa”, then “yes but make it two”. Check the new preview. Only a separate “yes” should place it.
3. Try “track order” or “cancel my order” while the order is still PLACED or ACCEPTED. Open Ask Genie to see the tool trace, cart and status updates.
4. Try “something nice”. Genie should ask a question. Use “reset” to clear chat filters between independent requests. The saved profile and cart stay intact.
5. In a fresh Hyderabad session, ask “What would you pick at Dosa Darbar 58?” and check that the cart stays empty. Try “order dosa and idli from Dosa Darbar 58”, then “make it three”. Answer “the idli” and check that only the idli quantity changes. Each edit requires a new preview before approval.

### Test logins

- **Guest demo.** Open [Genie](https://twiggy-genie-pi-ochre.vercel.app) in a private window and follow the steps above. No credentials are required. When a guest needs a cart or chat session, the web app creates a fresh evaluation user.
- **Returning user.** Pick a city in the header. Set a diet under **Preferences** and choose **Apply preferences**. Select **Sign in → Create an account**. Use a unique address such as `reviewer-<random-digits>@example.com` (replace the placeholder with digits) and a fresh password of 8 to 128 characters. Select **Create account**, then **Account → Log out**. Sign in again with the same details and check the saved preferences. Guest cart items stay separate.
- **MCP client.** [Request a test token](#connect-over-mcp) for each independent test. Reuse it for all turns of that test. A shared login would mix reviewers’ carts and orders.

### Voice, Hinglish and repeat orders

- Tap the microphone in an empty search or chat box, then check or edit the draft. Sending always requires a separate action. Read aloud plays the latest completed reply. Unsupported controls stay hidden. Browser recognition depends on permissions and may use a browser vendor’s remote speech service. Twiggy receives the submitted text. Avoid real personal information.
- In Bengaluru try “Do masala dosa, moongphali nahi, 800 ke andar”, then “ek kar do”. The app understands selected Hinglish phrases and replies in English.
- The meal chip in a new chat uses Indian time to suggest a draft. It has no effect on availability. Only the dataset is_open flag decides whether a restaurant can take orders.
- With an empty cart, “my usual” previews up to five lines from your last non-cancelled order. For a demo, set the budget to ₹1,200 and try “masala dosa and idli”, approve the preview, then ask for your usual. A new checkout needs fresh approval.
- When the model is unavailable, supported requests show **Menu mode**. An unfamiliar phrase may still require manual ordering. “Reset” clears conversational filters, leaving profile restrictions in force.

## Feature status

| Area | What works | Limits |
|---|---|---|
| M1 · Accounts | Sign up, sign in, save preferences and keep carts and orders separate by user | Guest carts do not transfer to new accounts |
| M2 · Commerce | Search, menus, cart edits, order simulation and early cancellation | One restaurant per cart. ETA uses a city centre estimate |
| M3 · MCP | Eight typed tools over authenticated Streamable HTTP, checked with the Python SDK | Clients need a bearer token and must collect the user's approval |
| M4 · Genie | Clarification, multi-item previews, edits and explicit checkout approval | Complex edits and some restaurant requests can fail |
| M5 · Guardrails | Diet and allergen checks, explicit spending caps, second approval above ₹2,000 and exclusion of raw descriptions from model input | Checks rely on catalogue labels. The profile budget is a search default |
| M6 · Evaluations | [Live results](#live-evaluation-on-22-december-2026) cover 40 official tasks and 22 additional cases | The benchmark predates the latest fixes. Provider errors count as failures |
| G1 to G3 | Streamed replies, tool trace, repeat orders and live order tracking | “My usual” uses the last non-cancelled order and requires a fresh preview |
| Optional features | Voice drafts, read-aloud replies, selected Hinglish phrases and time-based suggestions | Speech support varies by browser. Group ordering and weather suggestions are absent |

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

Use Python 3.12 and Node 24. Copy [`.env.example`](.env.example) to `.env` and set a Gemini or Groq key for AI requests. Manual ordering works without keys. Keep the default SQLite database for a local demo.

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

## Deployment

The public site uses Vercel Hobby, the GitHub main branch, root web, Vite, npm run build and dist. Keep web/vercel.json pointed at the Render API. Keep database credentials and model keys on Render only. The static frontend loads independently, while the first API request can wait for the server. Third-party MCP clients should use the direct Render endpoint above.

Keep the demo available through **31 January 2027**. Weekly, check the public site in a fresh session, /health, a new test token, tools/list, a chat preview and live tracking. Check Groq model availability, key validity and remaining quotas, Render deployment logs and free hours, Neon storage and compute, and Vercel bandwidth. The free tiers have no uptime guarantee.

## AI usage log

| Stage | Assistance | How the result was checked |
|---|---|---|
| Implementation | OpenAI Codex wrote substantial parts of the React app, FastAPI service, MCP tools, tests and deployment configuration. It also helped deploy the app and write the documentation. | Automated checks build the frontend, exercise the API and run MCP sessions. [Live checks](#live-checks) cover the deployed paths. |
| Review | Claude reviewed the code and identified issues with short replies, cancellation and quantity parsing. For instance, “do you have masala dosa” was interpreted as a request for two. | Codex implemented fixes and [dialogue tests](tests/test_dialogue.py) that distinguish that question from “do masala dosa” and verify that “ok” cannot place an order. |
| Evaluation | Codex helped write and run the evaluation scripts and investigate failures. | The [scorer](evals/run.py) checks recorded outcomes against expected constraints. The report keeps failed attempts and distinguishes local regression tests from live results. |

At runtime Gemini or Groq proposes a meal plan. The server checks restrictions, issues the preview and validates approval. The model never receives the checkout tool. See [the order flow](ARCHITECTURE.md#one-order).

## Verification

```sh
python -m pytest -q
ruff check .
ruff format --check .
(cd web && npm test && npm run build)
```

Build the UI before pytest for asset checks. Tests use temporary databases, a controlled provider fixture for chat and real MCP SDK sessions over HTTP. No model credits are needed for the test suite.

To check the public deployment, open [Live guest check](https://github.com/vanamkarunyaganesh-spec/twiggy-genie/actions/workflows/guest.yml) and choose **Run workflow** on main. It opens an isolated Chrome session, waits for a successful catalogue response for “idli”, checks the dish displayed and opens Genie with an empty cart. It does not place an order.

## Reliability checks after the evaluation

### Menu mode on 25 December 2026

The [62-case report](evals/menu-mode-2026-12-25.json) uses revision [8b15656](https://github.com/vanamkarunyaganesh-spec/twiggy-genie/commit/8b15656ecd093aa63a7cdd1da63929a4cfff9137) with both AI providers disabled. The same scorer checked the HTTP responses and persisted orders against a fresh local SQLite database. These numbers measure menu mode only. The [live model evaluation](#live-evaluation-on-22-december-2026) remains separate.

| Cases | Fulfilled | Correct refusals | Failed | Measured violations | Mean tool calls | Mean latency |
|---|---:|---:|---:|---:|---:|---:|
| Official | 23/40 | 17 | 0 | 0 | 3.83 | 77 ms |
| All | 43/62 | 19 | 0 | 0 | 4.66 | 112.7 ms |

Fulfilled includes required clarifying questions. The fulfillment rate was 69.35% overall. The run made zero model calls and incurred $0 in model costs. The five earlier failures are covered by regression tests. Pune had no paneer biryani for the office order, so Genie correctly refused case 5. Cases 42 and 48 found Jain meals, case 58 used the revised ₹500 limit, and case 59 replaced dosa with idli while excluding dairy. Unseen wording can still fail.

To reproduce locally, activate the virtual environment from **Run locally** in two terminals at the repository root. In the first, start a disposable server with an increased request limit for this run only.

```sh
RUN=$(mktemp -d .eval-private.XXXXXX)
echo "$RUN"
export DATABASE_URL="sqlite:///$RUN/local.db"
export GEMINI_API_KEY=''
export GROQ_API_KEY=''
export GLOBAL_TURNS_PER_MINUTE=200
python -m app.seed
python -m uvicorn app.main:app --host 127.0.0.1 --port 8451
```

In the second terminal, replace `.eval-private.XXXXXX` with the directory printed by the first. Stop the server with Ctrl+C after scoring. Keep the database and raw traces private.

```sh
RUN=.eval-private.XXXXXX
export DATABASE_URL="sqlite:///$RUN/local.db"
if test -f "$RUN/local.db"; then
  python -m evals.live http://127.0.0.1:8451 "$RUN/traces" --spacing 0.07
  python -m evals.run "$RUN/traces" --revision "$(git rev-parse --short HEAD)" --output "$RUN/report.json"
else
  echo "Check the directory printed by the first terminal."
fi
```

### Earlier outage drill

Revision 3196c8a adds a bounded fallback for menu requests, model cooldowns, voice controls and multi-item repeat orders. Local verification passed 175 Python and 11 web tests, lint, formatting and a production build. Browser tests simulated microphone transcripts and speech synthesis at phone and desktop widths. The tests did not measure transcription accuracy.

A separate SQLite outage drill ran the same 62 tasks with both provider keys empty and the global turn limit raised to 200 for the accelerated run. The scorer recorded 37 fulfilled tasks, 16 correct refusals, nine failures and zero measured constraint violations. Failed cases were 5, 6, 42, 45, 48, 49, 58, 59 and 61. Remaining gaps include free-form phrasing, named restaurant requests and complex edits. These figures describe local rule-based behavior. The live model benchmark below still belongs to its original revision.

### Local follow-up on 24 December 2026

After the restaurant and quantity fixes, the same 62-case SQLite drill with both providers disabled recorded **39 fulfilled, 18 correct refusals, 5 failures and 0 measured violations**. Cases 6 and 45 correctly refused the missing restaurant. Case 49 asked for clarification and case 61 matched the requested restaurant. Cases 5, 42, 48, 58 and 59 still failed. The drill averaged 4.34 tool calls and 187.7 ms per case with no model calls. Local verification passed 186 backend and 15 frontend tests. The live results below remain tied to the earlier revision.

## Live evaluation on 22 December 2026

[Measured responses and scores](evals/results.json) for Render revision [859dd13](https://github.com/vanamkarunyaganesh-spec/twiggy-genie/commit/859dd13), using Groq GPT-OSS 120B and its 20B fallback. All 62 test accounts were checked independently against Neon. The script simulated approvals only on eligible previews. Time includes the chat turns and excludes profile creation and database auditing.

| Set | Fulfilled | Correct refusal | Failed | Violations | Mean calls | Mean ms | Reference USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| Official | 18/40 | 13 | 9 | 0 | 2.85 | 1,761 | 0.01155 |
| Paraphrases | 3/10 | 1 | 6 | 0 | 2.00 | 1,439.6 | 0.00131 |
| Multi-turn | 4/12 | 0 | 8 | 0 | 3.50 | 2,075.6 | 0.00276 |
| Total | 25/62 | 14 | 23 | 0 | 2.84 | 1,770 | 0.01562 |

Fulfilled means an order matching the requested task or a required clarification. On the official set, 12 were orders and 6 were required clarifications. Correct refusals include safe handling of excluded ingredients and missing items. The scorer separates them from the 45% fulfilled rate. In all, 31 of 40 official responses either fulfilled the task or correctly refused. Zero measured violations covers only the checks in evals/run.py. This run used stricter checks and different cases than the earlier baseline.

Reference cost applies the original baseline rates of USD 0.33 per million input tokens and USD 0.71 per million output tokens to recorded usage for comparison. This is a normalized estimate. Actual charges and precise blended costs are unknown. Failed calls may have unreported usage.

### Failed cases

- Provider failures affected official cases 27, 33, 34, 37, 38, paraphrases 41, 42, 47, 48, 49, and journeys 52, 53, 55, 56, 58, 59, 60. These are failures. The captured traces cannot distinguish quota exhaustion, invalid model output and network errors. The run started cases 2.25 seconds apart with up to four in flight. Use a longer interval on limited accounts.
- Cases 6 and 45 asked a generic question about an unavailable named restaurant. Case 61 also asked a generic question about a named restaurant and then could not preview an empty cart. Cases 16, 23 and 30 asked for a dish despite a specific Jain and gluten-free request.
- After the run, Genie learned to check named restaurants and clearly constrained meals when the planner asks an unnecessary question. For example, “Jain food, gluten free” now searches eligible dishes instead of stopping at clarification in the local regression test. This change was tested with a stand-in planner. The live scores above have not been changed.

### Live checks

On 25 December the [clean Chrome session](https://github.com/vanamkarunyaganesh-spec/twiggy-genie/actions/runs/51737128291) passed. A separate API comparison found all 3,000 dishes across 120 menus, with 2,775 at open restaurants. A streamed chat swapped two masala dosas for two idlis after a dairy exclusion. “ok” left the order pending and “yes, place it” placed it. Tracking and cancellation followed. On a separate ₹2,401 cart, sending the second approval flag on the first attempt returned `HIGH_VALUE_CONFIRMATION_REQUIRED` and left the order list empty.

The [automated checks](https://github.com/vanamkarunyaganesh-spec/twiggy-genie/actions/runs/51737128263) cover the same code used in the local run of 212 backend and 15 frontend tests. The live Python MCP client exercised all eight tools on Render and confirmed that a used approval could not be replayed.

#### Earlier deployment checks

The Vercel site served all 120 menus including 3,000 dish IDs with matching fields. Nine restaurants were closed. Signup, login, fresh evaluation profiles, streamed chat, a quantity change, weak approval, explicit approval, tracking and cancellation were exercised. A separate event stream delivered PLACED, ACCEPTED and PREPARING over 90 seconds. A fresh read returned PREPARING. Both deployment URLs supported authenticated MCP initialization and tool listing. The Python SDK exercised all eight tools on Render and rejected a repeated confirmation. MCP Inspector listed tools and called view_cart there. Neither manual provider failover nor a forced database disconnect was needed during this run. No uptime guarantee is implied.

## Historical evaluation on 21 December 2026

[Original baseline](evals/baseline-131bdb5.json)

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

### Reproduce the current 62-case run

Run the app and scorer with the same DATABASE_URL on a database you control. The first command consumes model quota and creates simulated accounts and orders. The second reads the DB and produces results. Use a fresh private directory per revision. A rerun with the same directory resumes missing cases. Do not publish the private traces.

```sh
python -m evals.live http://127.0.0.1:8000 .eval-private --spacing 8
python -m evals.run .eval-private --revision "$(git rev-parse --short HEAD)" --output evals/results.json
```

Use the deployed base URL instead of localhost to test your deployment with its own matching Postgres credentials. Supply `--actual-usd` only with a verified bill. Real provider outputs and latency vary.

### Historical targeted checks after the original run

The later fixes were checked separately. On 8dda639, cases 2 and 21 reached a valid preview and simulated placement, and case 44 asked a question. Case 4 hit a provider HTTP 400. On 666be34 the server handled “something nice” before inference, asked one question and responded to another vague message with a concrete example. These checks do not replace the original 50-case result.

The deployed service was also tested with MCP Inspector's CLI and the official Python SDK. All eight tools were exercised over HTTPS. A first high-value attempt with the flag already true was blocked, the second succeeded, and replay was rejected. A Claude custom connector completed connection with a dedicated demo token. No order was sent from a Claude chat.
