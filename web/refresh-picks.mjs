// Run with a local seeded FastAPI server. Only the anonymous landing page uses these cards.
import { writeFile } from "node:fs/promises";
import { browseFilters, defaults, flatten, picks } from "./src/catalogue.js";

const filters = browseFilters("", defaults);
delete filters.allergens;
const url = new URL("http://127.0.0.1:8000/api/restaurants");
url.search = new URLSearchParams(filters);
const response = await fetch(url);
if (!response.ok) throw Error("Could not read local catalogue");
const { restaurants } = await response.json();
const cards = picks(flatten(restaurants)).slice(0, 4);
if (cards.length !== 4) throw Error("Seed the official dataset first");
await writeFile(
  new URL("./src/picks.json", import.meta.url),
  JSON.stringify(cards, null, 2) + "\n",
);
