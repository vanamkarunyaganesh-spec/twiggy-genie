// These suggestions only fill the draft. Commerce still checks is_open.
export function mealIdea(now = new Date()) {
  const h = Number(
    new Intl.DateTimeFormat("en-GB", {
      hour: "2-digit",
      hourCycle: "h23",
      timeZone: "Asia/Kolkata",
    }).format(now),
  );
  if (h >= 5 && h < 11)
    return { label: "Breakfast", draft: "Suggest a South Indian breakfast" };
  if (h >= 11 && h < 15)
    return { label: "Lunch", draft: "Suggest a filling lunch under ₹400" };
  if (h >= 15 && h < 18)
    return { label: "Snack", draft: "Suggest a snack under ₹250" };
  if (h >= 18 && h < 23)
    return { label: "Dinner", draft: "Suggest a dinner under ₹450" };
  return { label: "Late night", draft: "Suggest a light meal under ₹350" };
}

export function listen(Recognizer, writeDraft, finish) {
  let active = true;
  let recognition;
  const end = (notice = "") => {
    if (!active) return;
    active = false;
    finish(notice);
  };
  try {
    recognition = new Recognizer();
    recognition.lang = "en-IN";
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.onresult = (event) => {
      if (!active) return;
      const transcript = event.results[0]?.[0]?.transcript?.trim();
      if (transcript) writeDraft(transcript);
      end(transcript ? "" : "No speech detected. Try again or type.");
    };
    recognition.onerror = (event) =>
      end(
        event.error === "not-allowed"
          ? "Microphone access blocked. Type your order or allow access."
          : "Couldn’t hear that. Try again or type.",
      );
    recognition.onend = () => end();
    recognition.start();
  } catch {
    end("Voice unavailable. Please type your order.");
  }
  return () => {
    active = false;
    recognition?.abort();
  };
}

export function readReply(voice, Say, line, finish) {
  if (!line?.kind || line.user || !line.message) return;
  try {
    voice.cancel();
    const speech = new Say(line.message.replaceAll("₹", "rupees "));
    speech.lang = "en-IN";
    speech.onend = finish;
    speech.onerror = finish;
    voice.speak(speech);
  } catch {
    finish();
  }
}
