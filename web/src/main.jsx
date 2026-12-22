import React, { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  UserRound,
  MapPin,
  ChevronDown,
  Heart,
  ShoppingBag,
  SlidersHorizontal,
  ArrowUp,
  Leaf,
  Flame,
  Clock3,
  Plus,
  Minus,
  Star,
  ArrowRight,
  X,
  Check,
  Sparkles,
  Search,
  ChevronLeft,
  ChevronRight,
  Utensils,
  Info,
  Store,
  ShieldCheck,
} from "lucide-react";
import { Logo, DishArt, Doodles } from "./Art";
import {
  cities,
  diets,
  labels,
  defaults,
  baseName,
  picks,
  browseFilters,
  flatten,
  api,
  total,
} from "./catalogue";
import "./style.css";
import initialPicks from "./picks.json";

import { Dictate } from "./Voice";
import { Account, Conversation, useGenie } from "./Assistant";
import { apiData, cartRows } from "./client";
const quick = [
  [Leaf, "Veg under ₹300"],
  [Flame, "Something spicy"],
  [Clock3, "Within 30 min"],
  [Sparkles, "Surprise me"],
];
const format = (amount) => "₹" + amount.toLocaleString("en-IN");
const toggle = (list, v) =>
  list.includes(v) ? list.filter((x) => x !== v) : [...list, v];

function Modal({ title, close, children }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
      aria-label={title}
    >
      <div className="inside">
        <div className="row modalhead">
          <h2>{title}</h2>
          <button className="round" aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
function Preferences({ profile, apply, cart }) {
  const [draft, set] = useState(profile);
  return (
    <form
      className="prefs"
      onSubmit={(e) => {
        e.preventDefault();
        apply(draft);
      }}
    >
      <label className="field">
        Delivery address
        <input
          maxLength={300}
          value={draft.address}
          placeholder="Area or street (demo)"
          onChange={(e) => set({ ...draft, address: e.target.value })}
        />
      </label>
      <label className="field">
        Default budget (₹)
        <input
          type="number"
          min={1}
          max={1000000}
          required
          value={draft.budget || ""}
          onChange={(e) => set({ ...draft, budget: Number(e.target.value) })}
        />
      </label>
      <h3>What do you eat?</h3>
      <div className="grid">
        {Object.entries(diets).map(([k, name]) => (
          <button
            type="button"
            aria-pressed={draft.diet === k}
            key={k}
            onClick={() => set({ ...draft, diet: k })}
          >
            {name}
            {draft.diet === k && <Check />}
          </button>
        ))}
      </div>
      <h3>Ingredients to avoid</h3>
      <div className="grid">
        {Object.entries(labels).map(([k, name]) => (
          <button
            key={k}
            type="button"
            aria-pressed={draft.allergens.includes(k)}
            onClick={() =>
              set({ ...draft, allergens: toggle(draft.allergens, k) })
            }
          >
            {name}
            {draft.allergens.includes(k) && <Check />}
          </button>
        ))}
      </div>
      <p>
        Changing these filters resets saved dishes. Filters use the menu labels.
        Contact the restaurant about cross-contact if you have a food allergy.
      </p>
      {cart.length > 0 && <p>Changing your preferences clears the cart.</p>}
      <button className="primary">
        Apply preferences <ArrowRight />
      </button>
    </form>
  );
}
function Stepper({ item, cart, change }) {
  const count = cart.find((i) => i.id === item.id)?.quantity;
  return count ? (
    <div className="stepper">
      <button
        aria-label={"Remove one " + item.name}
        onClick={() => change(item, -1)}
      >
        <Minus />
      </button>
      {count}
      <button
        aria-label={"Add one " + item.name}
        onClick={() => change(item, 1)}
      >
        <Plus />
      </button>
    </div>
  ) : (
    <button
      className="add"
      aria-label={"Add " + item.name}
      onClick={() => change(item, 1)}
    >
      Add <Plus />
    </button>
  );
}
function Mark({ d }) {
  return (
    <i
      title={d.veg_type}
      aria-label={d.veg_type}
      className={"mark " + d.veg_type}
    />
  );
}
function DishCard({ d, save, saved, open, cart, change }) {
  return (
    <article>
      <button
        className="detail"
        onClick={() => open(d)}
        aria-label={"View " + d.name + " at " + d.restaurant.name}
      >
        <div className="visual">
          <DishArt dish={d} />
        </div>
        <div className="copy">
          <div className="dishname">
            <Mark d={d} />
            <h3>{baseName(d)}</h3>
          </div>
          <div className="restaurant">
            {d.restaurant.name}
            {d.name.includes(" (") &&
              " · " + d.name.slice(baseName(d).length + 1).replace(/[()]/g, "")}
          </div>
          <div className="metrics">
            <Star fill="currentColor" />
            {d.rating.toFixed(1)}
            <span>·</span>
            <Clock3 />
            {d.eta_minutes} min
          </div>
        </div>
      </button>
      <button
        className="round fav"
        aria-label={"Save " + d.name}
        aria-pressed={saved}
        onClick={save}
      >
        <Heart fill={saved ? "currentColor" : "none"} />
      </button>
      <div className="row price">
        <b>{format(d.price)}</b>
        <Stepper item={d} cart={cart} change={change} />
      </div>
    </article>
  );
}
function Cart({ cart, change, checkout, close }) {
  if (!cart.length)
    return (
      <div className="empty">
        <ShoppingBag />
        <h3>Your cart is empty</h3>
        <p>Pick a dish to get started.</p>
        <button className="primary" onClick={close}>
          Browse dishes
        </button>
      </div>
    );
  return (
    <>
      <h3 className="row start">
        <Store />
        {cart[0].restaurant.name}
      </h3>
      {cart.map((d) => (
        <div key={d.id} className="row line">
          <div>
            <strong>{d.name}</strong>
            <p>{format(d.price * d.quantity)}</p>
          </div>
          <Stepper item={d} cart={cart} change={change} />
        </div>
      ))}
      <div className="row line">
        <h3>Total</h3>
        <h3>{format(total(cart))}</h3>
      </div>
      <p className="row start">
        <Clock3 />
        Estimated delivery in {Math.max(...cart.map((x) => x.eta_minutes))} min
      </p>
      {total(cart) > 2000 && <p>Orders above ₹2,000 need two confirmations.</p>}
      <p className="notice">Simulated delivery · You won’t be charged.</p>
      <button className="primary" onClick={checkout}>
        Review cart <ArrowRight />
      </button>
    </>
  );
}
function App() {
  const [profile, setProfile] = useState(defaults),
    [draft, setDraft] = useState(""),
    [query, setQuery] = useState("");
  const [saved, setSaved] = useState([]),
    [onlySaved, setOnlySaved] = useState(false),
    [cart, setCart] = useState([]);
  const [panel, setPanel] = useState(""),
    [detail, setDetail] = useState(null),
    [menu, setMenu] = useState(null);
  const [items, setItems] = useState([]),
    [status, setStatus] = useState(""),
    [surprise, setSurprise] = useState(0);
  const [pending, setPending] = useState(null),
    [page, setPage] = useState(0),
    [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  // Existing sessions must load their own preferences before showing any dishes.
  const [restoring, setRestoring] = useState(() =>
    Boolean(sessionStorage.getItem("twiggy-token")),
  );
  const results = useRef(null);
  const close = () => {
    setPanel("");
    setError("");
    setMenu(null);
  };
  const logged = Boolean(sessionStorage.getItem("twiggy-user"));
  const creating = useRef(null);
  const writing = useRef(false);
  async function session() {
    if (sessionStorage.getItem("twiggy-token")) return;
    if (!creating.current)
      creating.current = apiData("eval/token", profile)
        .then(({ token }) => sessionStorage.setItem("twiggy-token", token))
        .finally(() => (creating.current = null));
    return creating.current;
  }
  async function refresh() {
    if (!sessionStorage.getItem("twiggy-token")) return;
    try {
      setCart(cartRows(await apiData("cart")));
    } catch (err) {
      setError(err.message);
    }
  }
  const genie = useGenie(session, refresh);
  function ask(message) {
    setError("");
    setPanel("Ask Genie");
    if (message) genie.send(message);
  }
  useEffect(() => {
    if (!restoring) return;
    apiData("profile")
      .then((p) => {
        setProfile(p);
        setRestoring(false);
        refresh();
      })
      .catch((e) => {
        setError(e.message);
        if (!sessionStorage.getItem("twiggy-token")) setRestoring(false);
      });
    apiData("orders")
      .then((orders) => genie.setOrder(orders[0] || null))
      .catch(() => {});
  }, [restoring, retry]);
  const f = browseFilters(query, profile);
  // Do not render the previous request while new preferences are being applied.
  const currentKey = JSON.stringify([query, profile, surprise, retry]);
  const [loadedKey, setLoadedKey] = useState(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    if (restoring) return;
    const controller = new AbortController();
    const filters = browseFilters(query, profile);
    async function load() {
      setLoading(true);
      setStatus("");
      setItems([]);
      setPage(0);
      try {
        const found = (await api("", filters, controller.signal)).restaurants;
        if (controller.signal.aborted) return;
        const rows = picks(flatten(found));
        setLoadedKey(currentKey);
        setItems(
          surprise && rows.length
            ? [rows[Math.floor(Math.random() * rows.length)]]
            : rows,
        );
        setStatus("");
      } catch {
        if (!controller.signal.aborted) setStatus("Couldn’t load the menu");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    load();
    return () => controller.abort();
  }, [query, profile, surprise, retry, restoring]);
  useEffect(() => {
    if (panel !== "Menu") return;
    const controller = new AbortController();
    const prefs = {
      diet: profile.diet,
      allergens: profile.allergens,
      exclude_allergens: onlySaved ? [] : f.exclude_allergens || [],
    };
    const id = detail.restaurant.id;
    async function fetchMenu() {
      try {
        const restaurant = await api(
          "/" + id + "/menu",
          prefs,
          controller.signal,
        );
        if (!controller.signal.aborted) setMenu(flatten([restaurant]));
      } catch {
        if (!controller.signal.aborted) setMenu([]);
      }
    }
    fetchMenu();
    return () => controller.abort();
  }, [panel, detail, profile, query]);
  function search(value) {
    const random = value === "Surprise me";
    setOnlySaved(false);
    setDraft(random ? "" : value);
    setQuery(random ? "" : value.trim());
    setSurprise(random ? (x) => x + 1 : 0);
    setPage(0);
    if (innerWidth < 760 && value)
      results.current.scrollIntoView({ behavior: "smooth" });
  }
  async function update(next) {
    if (writing.current) return;
    writing.current = true;
    try {
      await session();
      const stored = await apiData("profile", next, "PUT");
      setProfile(stored);
      setSaved([]);
      genie.setMessages([]);
      await refresh();
      search("");
      close();
    } catch (e) {
      setError(e.message);
    } finally {
      writing.current = false;
    }
  }
  async function change(item, amount, replace = false) {
    if (writing.current || genie.busy) return;
    if (
      !replace &&
      cart.length &&
      cart[0].restaurant.id !== item.restaurant.id
    ) {
      setPending(item);
      setPanel("Switch restaurant?");
      return;
    }
    writing.current = true;
    setError("");
    try {
      await session();
      const quantity =
        (cart.find((x) => x.id === item.id)?.quantity || 0) + amount;
      const result = await apiData("cart", {
        dish_id: item.id,
        quantity,
        mode: "set",
        replace_cart: replace,
      });
      setCart(cartRows(result));
      genie.setMessages([]);
      if (replace) close();
    } catch (e) {
      setError(e.message);
    } finally {
      writing.current = false;
    }
  }
  function open(d) {
    setDetail(d);
    setPanel("Dish details");
  }
  const showPicks =
    loading &&
    !restoring &&
    !onlySaved &&
    !query &&
    !surprise &&
    profile === defaults &&
    !sessionStorage.getItem("twiggy-token");
  const shown = showPicks
    ? initialPicks
    : onlySaved
      ? saved.filter((d) => d.restaurant.city === profile.city)
      : loadedKey === currentKey
        ? items
        : [];
  const count = cart.reduce((n, d) => n + d.quantity, 0);
  const active = profile.diet !== "nonveg" || profile.allergens.length > 0;
  const pref = active
    ? [
        diets[profile.diet],
        ...profile.allergens.map((a) => "No " + labels[a].toLowerCase()),
      ].join(" · ")
    : "Preferences";
  const pageSize = 4;
  return (
    <>
      <header>
        <nav className="wrap">
          <button
            className="brand"
            onClick={() => {
              setDraft("");
              search("");
            }}
          >
            <Logo />
            <strong>
              Twiggy <em>Genie</em>
            </strong>
          </button>
          <button
            className="location"
            onClick={() => setPanel("Choose your city")}
          >
            <MapPin />
            {profile.city}
            <ChevronDown />
          </button>
          <div className="actions">
            <button
              className="preferences login"
              aria-label="Account"
              onClick={() => setPanel("Account")}
            >
              <UserRound />
              <span>{logged ? "Account" : "Sign in"}</span>
            </button>
            <button
              className="preferences"
              aria-label="Preferences"
              onClick={() => setPanel("Food preferences")}
            >
              <SlidersHorizontal />
              <span>{active ? "Filters on" : "Preferences"}</span>
            </button>
            <button
              className="heart"
              aria-label="Saved dishes"
              aria-pressed={onlySaved}
              onClick={() => {
                setOnlySaved(!onlySaved);
                setPage(0);
              }}
            >
              <Heart fill={onlySaved ? "currentColor" : "none"} />
            </button>
            <button
              className="bag"
              aria-label={"Cart, " + count + " items"}
              onClick={() => {
                setPanel("Your cart");
                setError("");
              }}
            >
              <ShoppingBag />
              <span>Cart</span>
              <b>{count}</b>
            </button>
          </div>
        </nav>
      </header>
      <main>
        <section className="hero">
          <Doodles />
          <div className="center">
            <h1>
              What are you <em>craving?</em>
            </h1>
            <p>Tell Genie your budget, taste and dietary needs.</p>
            <form
              className="ask"
              onSubmit={(e) => {
                e.preventDefault();
                ask(draft);
                setDraft("");
              }}
            >
              <Sparkles />
              <input
                aria-label="Ask Genie about food"
                value={draft}
                maxLength={500}
                placeholder="Try “Spicy veg food under ₹300”"
                onChange={(e) => setDraft(e.target.value)}
              />
              {draft && (
                <button
                  type="button"
                  aria-label="Clear search"
                  onClick={() => {
                    setDraft("");
                    search("");
                  }}
                >
                  <X />
                </button>
              )}
              {!draft && (
                <Dictate disabled={Boolean(panel)} onDraft={setDraft} />
              )}
              <button className="send" aria-label="Send to Genie">
                <ArrowUp />
              </button>
            </form>
            <div className="chips">
              {quick.map(([Icon, text]) => (
                <button
                  key={text}
                  aria-pressed={
                    text === query ||
                    Boolean(text === "Surprise me" && surprise)
                  }
                  onClick={() => search(text)}
                >
                  <Icon />
                  {text}
                </button>
              ))}
            </div>
          </div>
        </section>
        {!panel && error && (
          <p role="alert" className="wrap">
            {error}
          </p>
        )}
        <section className="wrap results" ref={results}>
          <div className="row title">
            <h2>
              {onlySaved
                ? "Saved in " + profile.city
                : surprise
                  ? "Genie’s pick"
                  : query
                    ? "Search results"
                    : "Picks for you"}
            </h2>
            {query || surprise || onlySaved ? (
              <button
                className="reset"
                onClick={() => {
                  setDraft("");
                  search("");
                }}
              >
                Show all <X />
              </button>
            ) : null}
            {shown.length > pageSize && (
              <div className="controls">
                <button
                  className="round"
                  disabled={!page}
                  aria-label="Previous dishes"
                  onClick={() => setPage(page - 1)}
                >
                  <ChevronLeft />
                </button>
                <button
                  className="round"
                  aria-label="Next dishes"
                  disabled={(page + 1) * pageSize >= shown.length}
                  onClick={() => setPage(page + 1)}
                >
                  <ChevronRight />
                </button>
              </div>
            )}
          </div>
          {active && (
            <button
              className="profile"
              onClick={() => setPanel("Food preferences")}
            >
              <ShieldCheck />
              {pref}
            </button>
          )}
          {query && !onlySaved && (
            <details>
              <summary>Search filters · {profile.city}</summary>
              <p>
                {[
                  f.query,
                  f.veg_only ? "Vegetarian" : diets[f.diet],
                  f.max_price != null && "Up to " + format(f.max_price),
                  f.min_spice && "Spice 4–5",
                  f.max_eta_minutes != null &&
                    "Up to " + f.max_eta_minutes + " min",
                  ...[...f.allergens, ...(f.exclude_allergens || [])].map(
                    (a) => "No " + labels[a].toLowerCase(),
                  ),
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            </details>
          )}
          <div className="browse-row">
            <form
              className="browse"
              onSubmit={(e) => {
                e.preventDefault();
                search(e.target.elements.dish.value);
              }}
            >
              <Search />
              <input
                name="dish"
                key={query}
                maxLength={100}
                aria-label="Search menu"
                placeholder="Search menu"
                defaultValue={query}
              />
              <button>Search</button>
            </form>{" "}
            <button className="genie-open" onClick={() => ask()}>
              <Sparkles />
              Ask Genie
            </button>
          </div>
          <div className="cards" aria-live="polite">
            {shown.slice(page * pageSize, (page + 1) * pageSize).map((d) => (
              <DishCard
                key={d.id}
                d={d}
                open={open}
                save={() => {
                  setPage(onlySaved ? 0 : page);
                  setSaved(
                    saved.some((x) => x.id === d.id)
                      ? saved.filter((x) => x.id !== d.id)
                      : [...saved, d],
                  );
                }}
                saved={saved.some((x) => x.id === d.id)}
                cart={cart}
                change={change}
              />
            ))}
          </div>
          {loading && !onlySaved && !(restoring && error) && (
            <p className="menu-loading" role="status">
              {restoring
                ? "Loading your preferences…"
                : showPicks
                  ? "Checking availability and loading the full menu…"
                  : "Finding dishes…"}
            </p>
          )}
          {shown.length === 0 &&
            (onlySaved || !loading || (restoring && error)) && (
              <div className="empty">
                <Search />
                <h3>
                  {onlySaved
                    ? "No saved dishes here yet"
                    : restoring
                      ? "Couldn’t load your preferences"
                      : status || "No matching dishes"}
                </h3>
                <p>
                  {onlySaved
                    ? "Use the heart on a dish to save it for this session."
                    : status || restoring
                      ? "The server may still be starting up."
                      : "Try a dish name or change your filters. Restaurants may also be closed."}
                </p>
                <button
                  className="reset"
                  onClick={() => {
                    setError("");
                    setRetry(retry + 1);
                    if (onlySaved || (!status && !restoring)) search("");
                  }}
                >
                  {!onlySaved && (status || restoring)
                    ? "Try again"
                    : "Back to picks"}{" "}
                  <ArrowRight />
                </button>
              </div>
            )}
          <footer>
            <Info />
            Live menus · Simulated orders · Illustrative food photos
          </footer>
        </section>
      </main>
      {panel && (
        <Modal key={panel} title={panel} close={close}>
          {error && <p role="alert">{error}</p>}
          {panel === "Account" && <Account profile={profile} logged={logged} />}
          {panel === "Ask Genie" && (
            <Conversation
              genie={genie}
              cart={cart}
              edit={() => setPanel("Your cart")}
            />
          )}
          {panel === "Food preferences" && (
            <Preferences profile={profile} apply={update} cart={cart} />
          )}
          {panel === "Choose your city" && (
            <>
              {!!count && <p>Switching cities clears your cart.</p>}
              {cities.map((city) => (
                <button
                  className="row line city"
                  key={city}
                  onClick={() => update({ ...profile, city })}
                >
                  {city}
                  {city === profile.city && <Check />}
                </button>
              ))}
            </>
          )}
          {panel === "Your cart" && (
            <Cart
              {...{ cart, change, close }}
              checkout={() => ask("preview")}
            />
          )}
          {panel === "Switch restaurant?" && (
            <>
              <p>
                Your cart has dishes from {cart[0].restaurant.name}. Switch to{" "}
                {pending.restaurant.name} and replace your current items?
              </p>
              <button
                className="primary"
                onClick={() => change(pending, 1, true)}
              >
                Replace cart
              </button>
              <button className="cancel" onClick={close}>
                Keep current cart
              </button>
            </>
          )}
          {panel === "Dish details" && (
            <>
              <div className="visual large">
                <DishArt dish={detail} />
              </div>
              <h3>{detail.name}</h3>
              <p>
                {detail.restaurant.name} · {detail.eta_minutes} min ·{" "}
                {detail.rating} ★
              </p>
              <p>
                {detail.veg_type === "veg"
                  ? "Vegetarian"
                  : detail.veg_type === "egg"
                    ? "Contains egg"
                    : "Non-vegetarian"}
                {detail.jain_friendly && detail.veg_type === "veg"
                  ? " · Jain-friendly"
                  : ""}{" "}
                · Spice {detail.spice_level}/5
              </p>
              <p>
                Listed allergens ·{" "}
                {detail.allergens.map((x) => labels[x]).join(", ") ||
                  "None listed"}
              </p>
              <div className="row line">
                <b>{format(detail.price)}</b>
                <Stepper item={detail} cart={cart} change={change} />
              </div>
              <button className="primary" onClick={() => setPanel("Menu")}>
                <Utensils /> View full menu
              </button>
            </>
          )}
          {panel === "Menu" && (
            <>
              <h3>{detail.restaurant.name}</h3>
              <p>
                Listed hours · {detail.restaurant.open_hours} IST · Diet and
                allergen filters apply. Check prices and spice levels.
              </p>
              {!menu
                ? "Loading…"
                : !menu.length
                  ? "Menu unavailable"
                  : menu.map((d) => (
                      <div className="row line" key={d.id}>
                        <div>
                          <strong>{d.name}</strong>
                          <p>
                            {format(d.price)} · Spice {d.spice_level}/5 · {d.id}
                          </p>
                          <p>
                            {d.allergens.map((a) => labels[a]).join(", ") ||
                              "No listed allergens"}
                          </p>
                        </div>
                        {d.allowed && d.restaurant.is_open ? (
                          <Stepper item={d} cart={cart} change={change} />
                        ) : (
                          <small>
                            {!d.restaurant.is_open
                              ? "Closed"
                              : d.blocked_reason === "DIET_VIOLATION"
                                ? "Diet restriction"
                                : "Allergen"}
                          </small>
                        )}
                      </div>
                    ))}
            </>
          )}
        </Modal>
      )}
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
