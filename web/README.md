# Twiggy web client

Run the FastAPI server on port 8000, then run `npm ci` and `npm run dev` here. Vite forwards /api calls to FastAPI. The built app uses same-origin fetch and hashed assets served by FastAPI or Vercel.

- `src/main.jsx` manages catalogue, preferences and cart controls.
- `src/Assistant.jsx` handles accounts, streamed conversation and live order status.
- `src/client.js` sends bearer credentials only to relative API paths and decodes streamed JSON.
- `src/catalogue.js` maps shortcuts, cards and totals. The API owns eligibility and prices.
- Run `npm test` for client checks and `npm run build` to create dist. See NOTICE.txt for third-party licences.

## Vercel

Import the GitHub repository with `main` as the production branch. Set the root directory to `web`, use Vite, build with `npm run build` and publish `dist`. Keep all secrets on the backend. The external rewrites in `vercel.json` send requests to the Render service. If its hostname changes, update the destinations before redeploying.

The first four anonymous Hyderabad cards ship with the app. To regenerate them after a dataset update, start the local seeded API and run `node refresh-picks.mjs` here. The client immediately requests the live menu. Returning sessions load their saved profile first. Cart and checkout always require the backend.
