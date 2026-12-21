# Twiggy Genie web preview

This folder goes beside the existing Python app and data directories in the Twiggy Genie repository. Use Node 22.12+ and Python 3.12. The version tested used Node 24.24 and the Python requirements from the first catalogue milestone.

## Run against the local API

From the repository root, activate the Python environment, then run the following.

```sh
python -m app.seed
uvicorn app.main:app --port 8000
```

In another terminal, start the React interface.

```sh
cd web
npm ci
npm test
npm run dev
```

Open the local URL printed by Vite. It forwards /api to the FastAPI process on port 8000. The API checks actual IST restaurant hours. No API key is needed. npm run build generates dist/index.html for same-origin hosting with the Python API.

## Offline preview

Run these from the repository root after seeding and installing dependencies.

```sh
python -m web.snapshot
cd web
npm run build -- --mode snapshot
```

Open dist/index.html directly. This separate review build embeds a 19:00 IST snapshot from the Python menu function. It works offline. The regular build never falls back to a sample if a network request fails. Keep the review build out of production.

## Behaviour and scope

- src/main.jsx controls the React screens, preferences, favourites, cart and detail dialogs. Matching the active search to its result key prevents stale dishes from showing when preferences change.
- src/catalogue.js handles the preview shortcuts, API requests, result ordering and cart arithmetic. Picks favour variety across featured dishes. Prices, ratings and restaurant names come from the supplied dataset.
- The search understands dish or restaurant names, veg, spicy, under ₹300, within 30 min and simple exclusions such as no peanuts. Use Preferences for persistent restrictions in this browser session. An unsupported phrase can return no matches. Displayed amounts are in rupees. A price filter applies to each dish.
- The full menu allows browsing a restaurant beyond a particular search. Profile restrictions and ingredient exclusions apply. The cart covers one restaurant. A different restaurant requires explicit replacement. Changing profiles or city clears the cart. A change of diet or allergens also clears saved dishes.
- The illustrated bowl and line art live in src/Art.jsx. src/menu.webp contains nine generated food photographs for illustrative use. Other dishes use cuisine labels. The images do not establish ingredients or portion sizes.
- This is an interface prototype. No durable profile, real AI agent, MCP trace, order, payment or server-side cart exists here. The later authenticated backend must enforce all safety checks and preview approval. Do not use this preview as a submission URL.
