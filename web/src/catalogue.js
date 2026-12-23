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
export const defaults = {
  city: "Hyderabad",
  diet: "nonveg",
  allergens: [],
  budget: 500,
  address: "",
};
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

const shortcuts = {
  "Veg under ₹300": { veg_only: true, max_price: 300 },
  "Something spicy": { min_spice: 4 },
  "Within 30 min": { max_eta_minutes: 30 },
};
export function browseFilters(query, { city, diet, allergens }) {
  return {
    city,
    diet,
    allergens,
    limit: 20,
    ...(shortcuts[query] || { query }),
  };
}

export function flatten(menus) {
  return menus.flatMap(({ dishes, ...restaurant }) =>
    dishes.map((d) => ({ ...d, restaurant })),
  );
}
export async function api(path, params, signal) {
  const query = new URLSearchParams();
  for (const [key, v] of Object.entries(params)) {
    for (const value of [v].flat()) query.append(key, value);
  }
  const url = "/api/restaurants" + path + "?" + query;
  let response = await fetch(url, { signal });
  // A cold API can briefly return a gateway error. Only retry catalogue GETs.
  if (
    [502, 503, 504].includes(response.status) &&
    !response.headers.has("Retry-After")
  ) {
    await new Promise((resolve) => setTimeout(resolve, 750));
    signal?.throwIfAborted();
    response = await fetch(url, { signal });
  }
  if (!response.ok) throw Error("The catalogue could not be reached.");
  return response.json();
}
export const total = (items) =>
  items.reduce((sum, d) => sum + d.quantity * d.price, 0);
