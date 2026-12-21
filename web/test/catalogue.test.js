import test from "node:test";
import assert from "node:assert/strict";
import {
  defaults,
  browseFilters,
  picks,
  flatten,
  total,
} from "../src/catalogue.js";
import { cartRows, readEvents } from "../src/client.js";
test("Shortcut filters preserve diet and exclude address from the URL", () => {
  const f = browseFilters("Veg under ₹300", {
    ...defaults,
    allergens: ["peanut"],
    address: "Private",
  });
  assert.equal(f.max_price, 300);
  assert.equal(f.veg_only, true);
  assert.deepEqual(f.allergens, ["peanut"]);
  assert.equal(f.address, undefined);
});
test("Free text stays literal on the catalogue endpoint", () =>
  assert.equal(browseFilters("Dosa", defaults).query, "Dosa"));
test("Dish ids survive matching names", () => {
  const dish = { name: "Rice", rating: 4, price: 123 };
  const items = flatten([
    {
      id: "R001",
      dishes: [
        { ...dish, id: "D0001" },
        { ...dish, id: "D0002" },
      ],
    },
  ]);
  assert.equal(picks(items).length, 2);
});
test("Cart rows are built from server prices and IDs", () => {
  const rows = cartRows({
    restaurant_id: "R001",
    items: [{ dish_id: "D0001", price: 220, quantity: 2 }],
  });
  assert.equal(total(rows), 440);
  assert.equal(rows[0].id, "D0001");
  assert.equal(rows[0].restaurant.id, "R001");
});
test("Streaming parser handles fragmented NDJSON and SSE", async () => {
  const bytes = new TextEncoder().encode(
    '{"delta":"₹"}\ndata: {"status":"PLACED"}\n\n',
  );
  const rows = [];
  await readEvents(
    new Response(
      new ReadableStream({
        start(c) {
          for (const b of bytes) c.enqueue(Uint8Array.of(b));
          c.close();
        },
      }),
    ),
    (value) => rows.push(value),
  );
  assert.deepEqual(rows, [{ delta: "₹" }, { status: "PLACED" }]);
});
