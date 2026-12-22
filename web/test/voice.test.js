import test from "node:test";
import assert from "node:assert/strict";
import { mealIdea, listen, readReply } from "../src/voice.js";

test("suggestions use Indian local time across midnight", () => {
  for (const [time, category] of [
    ["00:30", "Breakfast"],
    ["06:30", "Lunch"],
    ["10:00", "Snack"],
    ["14:00", "Dinner"],
    ["18:30", "Late night"],
  ]) {
    const result = mealIdea(new Date("2026-12-22T" + time + ":00Z"));
    assert.equal(result.label, category);
    assert.match(result.draft, /^Suggest /);
  }
});
test("recognition produces one editable draft and ignores stale callbacks", () => {
  let recognizer;
  class Recognition {
    constructor() {
      recognizer = this;
    }
    start() {}
    abort() {
      this.off = true;
    }
  }
  const drafts = [];
  const cancel = listen(
    Recognition,
    (value) => drafts.push(value),
    () => {},
  );
  assert.equal(recognizer.lang, "en-IN");
  assert.equal(recognizer.continuous, false);
  assert.deepEqual(drafts, []);
  const receive = recognizer.onresult;
  receive({ results: [[{ transcript: "  yes, place it  " }]] });
  assert.deepEqual(drafts, ["yes, place it"]);
  cancel();
  receive({ results: [[{ transcript: "late" }]] });
  assert.equal(drafts.length, 1);
});
test("permission or recognition errors leave the input alone", () => {
  class Denied {
    start() {
      throw Error("denied");
    }
    abort() {}
  }
  let notice = "";
  listen(
    Denied,
    () => assert.fail(),
    (msg) => (notice = msg),
  );
  assert.match(notice, /type/i);
});
test("only completed assistant messages are spoken on demand", () => {
  const spoken = [];
  const voice = { speak: (u) => spoken.push(u), cancel: () => {} };
  class Say {
    constructor(text) {
      this.text = text;
    }
  }
  for (const line of [
    { user: true, message: "yes" },
    { message: "in progress" },
  ]) {
    readReply(voice, Say, line, () => {});
  }
  assert.equal(spoken.length, 0);
  readReply(voice, Say, { kind: "preview", message: "Total ₹240" }, () => {});
  assert.equal(spoken.length, 1);
  assert.equal(spoken[0].lang, "en-IN");
  assert.match(spoken[0].text, /240/);
});
