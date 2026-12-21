export const cities = [
  "Hyderabad",
  "Bengaluru",
  "Mumbai",
  "Delhi",
  "Pune",
  "Chennai",
];
export const diets = {
  nonveg: "All food",
  veg: "Vegetarian",
  eggetarian: "Egg & veg",
  jain: "Jain",
};
export const labels = {
  peanut: "Peanut",
  tree_nut: "Tree nuts",
  dairy: "Dairy",
  gluten: "Gluten",
  egg: "Egg",
  soy: "Soy",
  shellfish: "Shellfish",
};
export const defaults = { city: "Hyderabad", diet: "nonveg", allergens: [] };
export const names = [
  "Hyderabadi Chicken Biryani",
  "Masala Dosa",
  "Paneer Tikka Salad",
  "Prawn Curry",
  "Idli Sambar",
  "Veg Dum Biryani",
  "Gulab Jamun",
  "Paneer Butter Masala",
  "Veg Hakka Noodles",
];
export const baseName = (d) => d.name.split(" (")[0];
export function photo(d) {
  const name = baseName(d).replace("Mysore Masala Dosa", "Masala Dosa");
  return names.indexOf(name);
}
export function picks(items) {
  const chosen = [];
  const seen = new Set();
  const ranked = [...items].sort(
    (a, b) =>
      b.rating - a.rating || a.price - b.price || a.id.localeCompare(b.id),
  );
  for (const name of names) {
    const d = ranked.find((d) => baseName(d) === name);
    if (d) {
      chosen.push(d);
      seen.add(name);
    }
  }
  for (const d of ranked)
    if (!seen.has(baseName(d))) {
      chosen.push(d);
      seen.add(baseName(d));
    }
  return [...chosen, ...ranked.filter((d) => !chosen.includes(d))];
}

// Only interpret the advertised search shortcuts. An unknown phrase stays a literal query.
export function parse(text, profile) {
  const filters = { ...profile, limit: 20 };
  let q = text
    .trim()
    .toLowerCase()
    .replace(/\bnon[- ]?veg(?:etarian)?\b/g, "nonveg");
  const use = (re, fn) => {
    q = q.replace(re, (match, value) => {
      fn(value);
      return " ";
    });
  };
  use(
    /(?:under|below|up to|max|₹)\s*₹?\s*(\d+)\b(?!\s*min)/,
    (n) => (filters.max_price = Number(n)),
  );
  use(
    /(?:in|under|within|ready in)?\s*(\d+)\s*min(?:ute)?s?\b/,
    (n) => (filters.max_eta_minutes = Number(n)),
  );
  use(/\b(?:something )?spicy\b/, () => (filters.min_spice = 4));
  use(/\b(?:vegetarian|veg only|veg)\b/, () => (filters.veg_only = true));

  const exclude = new Set();
  for (const [alias, keys] of Object.entries({
    nuts: ["peanut", "tree_nut"],
    peanuts: ["peanut"],
    "tree nuts": ["tree_nut"],
    eggs: ["egg"],
    milk: ["dairy"],
    ...Object.fromEntries(Object.keys(labels).map((x) => [x, [x]])),
  })) {
    use(new RegExp("\\b(?:no|without) " + alias + "\\b"), () =>
      keys.forEach((x) => exclude.add(x)),
    );
  }
  if (exclude.size) filters.exclude_allergens = [...exclude];
  const clean = q
    .replace(/[,?!]/g, " ")
    .replace(
      /\b(?:show me|find me|please|i want|something|food|ready|and|in|i'm|i am|for me|order)\b/g,
      " ",
    )
    .replace(/\s+/g, " ")
    .trim();
  if (clean) filters.query = clean;
  return filters;
}

export function flatten(menus) {
  return menus.flatMap(({ dishes, ...restaurant }) =>
    dishes.map((d) => ({ ...d, restaurant })),
  );
}
export function offlineMenu(menu, f) {
  const excluded = [...f.allergens, ...(f.exclude_allergens || [])];
  return {
    ...menu,
    dishes: menu.dishes.map((d) => {
      const reason = !d.diets.includes(f.diet)
        ? "DIET_VIOLATION"
        : d.allergens.some((a) => excluded.includes(a))
          ? "ALLERGEN_VIOLATION"
          : null;
      return { ...d, allowed: !reason, blocked_reason: reason };
    }),
  };
}
export function offlineSearch(menus, f) {
  return menus
    .filter((r) => r.city === f.city && r.is_open)
    .sort((a, b) => b.rating - a.rating || a.id.localeCompare(b.id))
    .map((r) => offlineMenu(r, f))
    .map((r) => ({
      ...r,
      dishes: r.dishes
        .filter(
          (d) =>
            d.allowed &&
            (!f.query ||
              d.name.toLowerCase().includes(f.query) ||
              r.name.toLowerCase().includes(f.query)) &&
            (!f.veg_only || d.veg_type === "veg") &&
            d.price <= (f.max_price ?? Infinity) &&
            d.eta_minutes <= (f.max_eta_minutes ?? Infinity) &&
            d.spice_level >= (f.min_spice ?? 0),
        )
        .sort(
          (a, b) =>
            b.rating - a.rating ||
            a.price - b.price ||
            a.id.localeCompare(b.id),
        )
        .slice(0, 3),
    }))
    .filter((r) => r.dishes.length)
    .slice(0, f.limit);
}
export async function api(path, params, signal) {
  const query = new URLSearchParams();
  for (const [key, v] of Object.entries(params)) {
    for (const value of [v].flat()) query.append(key, value);
  }
  const response = await fetch("/api/restaurants" + path + "?" + query, {
    signal,
  });
  if (!response.ok) throw Error("The catalogue could not be reached.");
  return response.json();
}
export function changeQuantity(cart, item, change) {
  if (cart.length && cart[0].restaurant.id !== item.restaurant.id)
    throw Error("Choose just one restaurant");
  if (item.allowed === false || !item.restaurant.is_open)
    throw Error("Dish unavailable");
  const existing = cart.find((d) => d.id === item.id);
  if (!existing)
    return change > 0 ? [...cart, { ...item, quantity: change }] : cart;
  return cart
    .map((d) =>
      d.id === item.id ? { ...d, quantity: d.quantity + change } : d,
    )
    .filter((d) => d.quantity > 0);
}
export const total = (items) =>
  items.reduce((sum, d) => sum + d.quantity * d.price, 0);
