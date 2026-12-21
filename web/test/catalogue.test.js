import test from "node:test";
import assert from "node:assert/strict";
import {
  defaults,
  browseFilters,
  picks,
  flatten,
  total,
} from "../src/catalogue.js";
import { cartRows, readEvents, trackEvents } from "../src/client.js";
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

test("Tracking reconnects after a dropped stream and stops on delivery", async () => {
  const rows = [];
  let attempts = 0;
  await trackEvents(
    async () => {
      attempts++;
      if (attempts === 2) throw Error("Connection lost");
      return new Response(
        "data: " +
          JSON.stringify({ status: attempts === 1 ? "PLACED" : "DELIVERED" }) +
          "\n\n",
      );
    },
    ({ status }) => rows.push(status),
    new AbortController().signal,
    0,
  );
  assert.equal(attempts, 3);
  assert.deepEqual(rows, ["PLACED", "DELIVERED"]);
});

test("Closing the page stops reconnects", async () => {
  const controller = new AbortController();
  let attempts = 0;
  await trackEvents(
    async () => {
      attempts++;
      controller.abort();
      return new Response('data: {"status":"PLACED"}\n\n');
    },
    () => assert.fail("Stale update"),
    controller.signal,
    0,
  );
  assert.equal(attempts, 1);
});
