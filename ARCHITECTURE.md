# Twiggy architecture

## Boundaries

FastAPI serves React assets, REST routes and the official Python SDK's stateless Streamable HTTP transport in one Render container. [Vercel](https://twiggy-genie-pi-ochre.vercel.app) serves the same React build independently, forwarding the API and MCP routes to Render. A cold API can delay a request even when the landing page is available. The client reconnects interrupted order streams with a fresh read of the current stage. It never automatically resends checkout. PostgreSQL holds ten tables. The local setup uses SQLite. The API returns catalogue fields from an explicit allowlist. Free-form descriptions, including the injected instructions in the source data, never reach the model.

```mermaid
flowchart TD
  A["External assistant"] --> B["Bearer auth at /mcp"]
  C["React"] --> D["Genie at /api/chat"]
  C --> E["REST cart and profile"]
  D --> F["Gemini or Groq proposes a plan"]
  F --> D
  B --> G["Eight typed MCP tools"]
  D --> G
  G --> H["Commerce rules"]
  E --> H
  H --> I["PostgreSQL"]
```

## Data model

The ten tables in [app/models.py](app/models.py) use the same relationships on PostgreSQL and local SQLite. Account creation adds one profile and an empty cart. A guest gets a separate user ID and follows the same ownership rules.

```mermaid
erDiagram
    users ||--|| profiles : has
    users ||--o{ tokens : holds
    users ||--|| carts : owns
    restaurants |o--o{ carts : supplies
    restaurants ||--o{ dishes : offers
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : identifies
    users ||--o{ confirmations : requests
    users ||--o{ chat_sessions : starts
    chat_sessions }o--o| confirmations : references
    users ||--o{ orders : places
    restaurants ||--o{ orders : receives
    confirmations ||--o| orders : authorizes
```

| Decision | Reason and trade-off |
|---|---|
| Key each cart by `user_id` and each line by `(user_id, dish_id)` | Each dish has one quantity per cart. An empty cart can have no restaurant. This design supports one active basket per user. |
| Store an item snapshot and total on both the confirmation and the order | Editing a cart cannot rewrite a preview or a past order. The snapshots duplicate data, so checkout rechecks the live menu and cart version before accepting one. |
| Include `user_id` in the chat and order foreign keys to confirmations | A pending preview and a placed order can only reference a confirmation belonging to the same user. A unique `orders.confirmation_id` also prevents two orders from sharing a preview. |

For example, changing one dosa to two increments `carts.version`. The old preview still describes one dosa. Its `confirmations.cart_version` no longer matches, so the user must approve a new preview.

## One order

1. Signup hashes the password with Argon2. Login or the test-token endpoint returns an opaque token. The database stores a SHA-256 digest with a seven-day expiry. The UI stores its bearer token in sessionStorage. Log out to revoke that token. Avoid real personal data on this demo.
2. The MCP wrapper authenticates only /mcp and /mcp/. It sets an actor in a request-local ContextVar and resets it in finally. Tools accept no user ID. Unknown parameters fail before mutation. Each database operation has its own session.
3. The planner sees the message, cart item names and quantities, and bounded fields from a pending clarification. It receives no chat transcript. It can return a validated plan via plan_meal. It never receives a checkout tool, bearer token, address or raw restaurant descriptions. If both models fail, simple_order accepts only a limited menu grammar. It labels the result Menu mode and returns an explicit error for unfamiliar requests. Explicit confirmation, manual preview, cancellation and status commands can work without model inference.
4. Genie calls the same SDK tools in-process using the authenticated actor. A 12-call bound limits a turn. Up to five item searches intersect by restaurant ID. Genie checks the total and sends a single add_to_cart with the other lines in extras. Each update checks the observed cart version for grouped edits. An exception rolls back the entire transaction. A single unclear request prompts a question. A second unclear request provides an example. Per-user state preserves additive exclusions and the last explicit budget until reset or checkout. Within a turn the model can only tighten it. Search limits lunch and dinner to a list of main-dish keywords. A specific dish is matched by words across cuisines. A suggested alternative must share its family or an explicitly requested cuisine. When an alternative is offered, accepting it produces a preview and still needs a separate approval.
5. The cart belongs to one restaurant and one user. Profile changes clear it. Adding or changing quantities increments its version. Preview checks availability and prices and saves the version, line items, total, exclusions and expiry. Chat renders these values directly. Whole-message approval is required. A weak reply like “ok” keeps the preview and asks for a clear yes. A bare cancel declines a pending preview first, otherwise it requests cancellation of the latest non-cancelled order. A sentence such as “yes but make it two” is an edit.
6. Placement locks the cart row, rechecks the owner, expiry, version, current items, total, restrictions and availability. A high-value challenge stores challenged_at on the first attempt. A later explicit approval can succeed. An atomic conditional update consumes the confirmation, inserts a unique order and clears the cart in a transaction. A competing placement cannot consume it again. SQLite uses a write lock in tests.
7. The simulator derives status from elapsed time at 0, 30, 90, 240 and 420 seconds. Cancellation is allowed only in PLACED and ACCEPTED. The UI reads order events via authenticated fetch and SSE. Chat uses newline-delimited JSON with tool events followed by word chunks of the server-rendered reply. This is application streaming, not raw model tokens.

## Catalogue decisions

- Search matches all dish words with simple plural normalization. Multiword names can match restaurants. Cuisine is a fallback. Each matching restaurant exposes up to three ranked dishes and the menu tool returns all dishes with eligibility labels.
- Only the dataset is_open flag controls availability. Listed hours are informational. ETA is the ceiling of prep time plus three minutes per kilometre using great-circle distance. Address text is stored, but the location estimate uses the city’s restaurant centroid.
- Veg excludes eggs and meat. Jain also requires the Jain flag. Eggetarian permits veg and egg. Nonveg permits all three. Exclusions use the seven supplied allergen categories. Missing labels and kitchen cross-contact cannot be inferred.
- Profile budget is a default for search. The whole-cart cap passed to preview is reapplied at placement. Third-party clients must carry conversational restrictions themselves.

## Limits

The Render process uses one worker. Chat turns use in-process locks. Scaling across workers would require cross-process chat serialization. Checkout already uses database transactions. The evaluation-token endpoint intentionally creates public demo accounts. Before a commercial rollout this would require access controls, creation limits, retention controls and abuse monitoring. Browser storage is accessible to same-origin scripts. The free host can cold-start and model accounts have quotas.


## Availability and capacity

The frontend bundles four Hyderabad picks for anonymous visitors and loads the live menu over /api. For a returning session it fetches the saved profile first. Use the direct Render /mcp URL for external clients. No service keys are sent to Vercel. SQLAlchemy checks pooled connections before reuse with pool_pre_ping.

The planner tries the configured Gemini model if a key exists, then GROQ_MODEL and the distinct comma-separated GROQ_FALLBACK_MODELS, once each. Validation errors, timeouts and HTTP failures permit fallback. The single worker keeps a rolling minute of admitted planner turns, with defaults of 10 per user and 45 globally. This bounds turns, not billable attempts. Direct commerce calls, test tokens and explicit approvals do not need inference. HTTP 429 triggers a bounded cooldown per model. The manual cart remains available even if the chat limit is reached.

## Verification

The offline tests use a stand-in planner and an actual local MCP server. The live runner creates isolated users, saves anonymised traces outside the repository and compares persisted records using a separate database query. The scorer checks identity, quantity, city, restaurant availability, labels, totals and distance-derived ETA. Twelve extra journeys cover edits, safety and multi-turn behavior. The checks cover the supplied benchmark and cannot establish performance on unseen requests.


## Voice and repeat orders

Voice.jsx uses a browser recognizer for Indian English when available. The recognizer can only fill a draft. It has no reference to the send or checkout functions. Read aloud sends a completed assistant reply to the browser speech synthesizer on a button press. The time suggestion uses Asia/Kolkata and edits a draft without triggering a network request.

Explicit edit commands can bypass inference. The menu fallback in app/agent/simple.py recognizes a restricted set of complete phrases, looks up dish words from the dataset, and returns the same typed Plan as the LLM. It does not decide availability, price or safety. Genie still uses search_restaurants, add_to_cart and preview_order. Model errors and cooldown attempts appear in usage metadata without credentials.

For a repeat order, read_state loads the user's most recent non-cancelled order. Genie checks the live menu and current restrictions, then adds up to five lines in one version-checked transaction. A conflict leaves the original basket intact. The new preview has its own expiry, total and single-use ID.
