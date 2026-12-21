# Twiggy web client

Run the FastAPI server on port 8000, then run `npm ci` and `npm run dev` here. Vite forwards /api calls to FastAPI. The built app uses same-origin fetch and hashed assets served by FastAPI.

- `src/main.jsx` manages catalogue, preferences and cart controls.
- `src/Assistant.jsx` handles accounts, streamed conversation and live order status.
- `src/client.js` sends bearer credentials only to relative API paths and decodes streamed JSON.
- `src/catalogue.js` maps shortcuts, cards and totals. The API owns eligibility and prices.
- Run `npm test` for five client checks and `npm run build` to create dist. See NOTICE.txt for third-party licences.
