import React, { useRef, useEffect, useState } from "react";
import { ArrowUp, Sparkles, ShoppingBag, Bike, ArrowRight } from "lucide-react";
import { Dictate, Replay } from "./Voice";
import { mealIdea } from "./voice";
import { total } from "./catalogue";
import { apiData, readEvents, request, trackEvents } from "./client";

export function Account({ profile, logged }) {
  const [signup, setSignup] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  async function submit(event) {
    event.preventDefault();
    const credentials = Object.fromEntries(new FormData(event.currentTarget));
    setPending(true);
    try {
      if (logged) {
        await apiData("auth/logout", {});
        sessionStorage.removeItem("twiggy-token");
        sessionStorage.removeItem("twiggy-user");
      } else {
        const result = await apiData(
          signup ? "auth/signup" : "auth/login",
          signup ? { ...credentials, profile } : credentials,
        );
        sessionStorage.setItem("twiggy-token", result.token);
        sessionStorage.setItem("twiggy-user", "1");
      }
      location.reload();
    } catch (e) {
      setError(e.message);
      setPending(false);
    }
  }
  return (
    <form onSubmit={submit}>
      {logged ? (
        <p>Your profile and orders are saved to your account.</p>
      ) : (
        <>
          <p>
            {signup
              ? "Save your current preferences to a new account."
              : "Sign in to see your saved profile and orders."}{" "}
            Guest cart items stay in the guest session.
          </p>
          <label className="field">
            Email
            <input required name="email" type="email" autoComplete="email" />
          </label>
          <label className="field">
            Password
            <input
              required
              name="password"
              type="password"
              minLength={8}
              maxLength={128}
              autoComplete={signup ? "new-password" : "current-password"}
              placeholder="At least 8 characters"
            />
          </label>
        </>
      )}
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={pending}>
        {logged ? "Log out" : signup ? "Create account" : "Sign in"}
        <ArrowRight />
      </button>
      {!logged && (
        <button
          className="cancel"
          type="button"
          onClick={() => {
            setSignup(!signup);
            setError("");
          }}
        >
          {signup ? "I already have an account" : "Create an account"}
        </button>
      )}
    </form>
  );
}

export function useGenie(session, refresh) {
  const [messages, setMessages] = useState([]);
  const [order, setOrder] = useState(null);
  const [busy, setBusy] = useState(false);
  const sending = useRef(false);
  useEffect(() => {
    if (!order || ["DELIVERED", "CANCELLED"].includes(order.status)) return;
    const controller = new AbortController();
    trackEvents(
      () =>
        request(
          "orders/" + order.order_id + "/events",
          null,
          "GET",
          controller.signal,
        ),
      setOrder,
      controller.signal,
    ).catch((error) => {
      if (!controller.signal.aborted)
        setMessages((rows) => [...rows, { message: error.message }]);
    });
    return () => controller.abort();
  }, [order?.order_id, ["CANCELLED", "DELIVERED"].includes(order?.status)]);
  async function send(value) {
    const message = value.trim();
    if (!message || sending.current) return;
    sending.current = true;
    setBusy(true);
    const line = { tools: [], message: "" };
    const update = () =>
      setMessages((rows) => [...rows.slice(0, -1), { ...line }]);
    setMessages((rows) => [...rows, { user: true, message }, line]);
    try {
      await session();
      const response = await request("chat", { message, stream: true });
      await readEvents(response, (event) => {
        if (event.tool) line.tools = [...line.tools, event.tool];
        if (event.delta) line.message += event.delta;
        if (event.result) {
          Object.assign(line, event.result);
          if (line.order) setOrder(line.order);
        }
        update();
      });
      if (!line.kind)
        throw Error(
          "Connection interrupted. Check your cart and order status before retrying.",
        );
    } catch (e) {
      line.message = e.message;
      update();
    } finally {
      try {
        await refresh();
      } finally {
        sending.current = false;
        setBusy(false);
      }
    }
  }
  return { send, messages, setMessages, order, setOrder, busy };
}
export function Conversation({ genie, cart, edit }) {
  const [draft, setDraft] = useState("");
  const { messages, send, busy, order } = genie;
  const last = messages.at(-1);
  const idea = mealIdea();
  const log = useRef(null);
  useEffect(() => {
    log.current.scrollTop = log.current.scrollHeight;
  }, [messages]);
  const confirm =
    last?.kind === "preview" ||
    last?.kind === "second" ||
    last?.kind === "confirm_needed" ||
    last?.alternative;
  return (
    <div className="genie">
      <div className="conversation" ref={log} role="log">
        <div className="bubble">
          <Sparkles /> Tell me what you’d like, your budget and any ingredients
          to avoid. I’ll show you a preview before ordering.
          {!messages.length && (
            <div className="meal-ideas">
              <button
                disabled={busy || !!draft}
                onClick={() => setDraft(idea.draft)}
              >
                {idea.label} idea · IST
              </button>
              {!cart.length && (
                <button
                  disabled={busy || !!draft}
                  onClick={() => setDraft("My usual")}
                >
                  My usual
                </button>
              )}
            </div>
          )}
        </div>
        {messages.map((m, i) => (
          <div key={i} className={m.user ? "bubble mine" : "bubble"}>
            {!!m.tools?.length && (
              <div className="trace">
                {m.tools.map((name, index) => (
                  <span key={index}>{name.replaceAll("_", " ")}</span>
                ))}
              </div>
            )}
            {m.message || "Checking…"}
            {m === last && <Replay line={m} />}
            {m.choices?.map((d) => (
              <button
                className="choice"
                key={d.id}
                disabled={busy || m !== last}
                onClick={() => send("Choose " + d.id)}
              >
                {d.name} · {d.restaurant} · ₹{d.price}
              </button>
            ))}
          </div>
        ))}
      </div>
      {order && (
        <div className="tracking">
          <Bike /> {order.status.replaceAll("_", " ")} · ₹{order.total}
          {["PLACED", "ACCEPTED"].includes(order.status) && (
            <button disabled={busy} onClick={() => send("cancel my order")}>
              Cancel order
            </button>
          )}
        </div>
      )}
      <button className="cartstrip" disabled={busy} onClick={edit}>
        <ShoppingBag />
        <span>
          {cart.length
            ? cart.map((d) => d.quantity + " × " + d.name).join(", ")
            : "Your cart is empty"}
        </span>
        <b>₹{total(cart)}</b>
      </button>
      <div className="shortcuts">
        {confirm ? (
          <>
            <button disabled={busy} onClick={() => send("yes")}>
              {last.alternative
                ? "Preview instead"
                : last.kind === "second"
                  ? "Yes, confirm again"
                  : "Yes, place order"}
            </button>
            <button disabled={busy} onClick={() => send("no")}>
              No thanks
            </button>
          </>
        ) : (
          <>
            {cart.length > 0 ? (
              <button disabled={busy} onClick={() => send("preview")}>
                Review cart
              </button>
            ) : (
              <button
                disabled={busy}
                onClick={() => send("Suggest a veg meal under ₹400")}
              >
                Veg under ₹400
              </button>
            )}
            <button disabled={busy} onClick={() => send("track order")}>
              Track order
            </button>
            <button disabled={busy} onClick={() => send("reset")}>
              Reset filters
            </button>
          </>
        )}
      </div>
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          send(draft);
          setDraft("");
        }}
      >
        <input
          autoFocus
          maxLength={500}
          aria-label="Message Genie"
          placeholder="Message Genie…"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        {!draft && <Dictate disabled={busy} onDraft={setDraft} />}
        <button
          className="send"
          aria-label="Send message"
          disabled={busy || !draft.trim()}
        >
          <ArrowUp />
        </button>
      </form>
      <small>Simulated orders only · No payment or delivery</small>
    </div>
  );
}
