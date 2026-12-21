import test from "node:test";
import assert from "node:assert/strict";
import {
  parse,
  defaults,
  picks,
  changeQuantity,
  total,
  offlineMenu,
  offlineSearch,
  flatten,
} from "../src/catalogue.js";
const dish = {
  id: "D1",
  name: "Rice",
  price: 200,
  eta_minutes: 26,
  allergens: ["peanut"],
  diets: ["veg", "nonveg"],
  spice_level: 4,
  rating: 4.2,
};
const menu = {
  id: "R1",
  city: "Hyderabad",
  name: "Restaurant",
  is_open: true,
  dishes: [dish],
};
const item = flatten([menu])[0];
test("The example search applies all three filters", () => {
  const f = parse("Spicy veg food under ₹300", defaults);
  assert.equal(f.veg_only, true);
  assert.equal(f.min_spice, 4);
  assert.equal(f.max_price, 300);
  assert.equal(f.query, undefined);
});
test("Exclusions from a search are added to profile restrictions", () => {
  const f = parse("Biryani in 30 minutes, no nuts", {
    ...defaults,
    allergens: ["gluten"],
  });
  assert.deepEqual(f.allergens, ["gluten"]);
  assert.deepEqual(f.exclude_allergens, ["peanut", "tree_nut"]);
  assert.equal(f.query, "biryani");
  assert.equal(f.max_eta_minutes, 30);
  assert.equal(
    offlineMenu(menu, f).dishes[0].blocked_reason,
    "ALLERGEN_VIOLATION",
  );
});
test("Closed restaurants and conflicting diets are filtered out", () => {
  assert.equal(
    offlineSearch([{ ...menu, is_open: false }], parse("", defaults)).length,
    0,
  );
  assert.equal(
    offlineSearch([menu], parse("", { ...defaults, diet: "jain" })).length,
    0,
  );
  assert.equal(offlineSearch([menu], parse("rice", defaults)).length, 1);
});
test("A cart uses IDs, calculates totals and removes the last item", () => {
  const two = changeQuantity(changeQuantity([], item, 1), item, 1);
  assert.equal(total(two), 400);
  assert.equal(changeQuantity(two, item, -2).length, 0);
  assert.equal(picks([item, { ...item, id: "D2" }]).length, 2);
});
test("Blocked items and unconfirmed restaurant changes are refused", () => {
  const cart = changeQuantity([], item, 1);
  assert.throws(() => changeQuantity(cart, { ...item, allowed: false }, 1));
  assert.throws(() =>
    changeQuantity(
      cart,
      { ...item, restaurant: { id: "R2", is_open: true } },
      1,
    ),
  );
  assert.equal(total(cart), 200);
});
