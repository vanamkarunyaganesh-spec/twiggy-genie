import React, { useEffect, useRef, useState } from "react";
import { Mic, Square, Volume2 } from "lucide-react";
import { listen, readReply } from "./voice";

export function Dictate({ onDraft, disabled }) {
  const [recording, setRecording] = useState(false);
  const [note, setNote] = useState("");
  const cancel = useRef(null);
  const Recognizer = window.SpeechRecognition || window.webkitSpeechRecognition;
  useEffect(() => () => cancel.current?.(), []);
  useEffect(() => {
    if (disabled) {
      cancel.current?.();
      cancel.current = null;
      setRecording(false);
      setNote("");
    }
  }, [disabled]);
  if (!Recognizer) return null;
  function toggle() {
    if (recording) {
      cancel.current?.();
      setRecording(false);
      return;
    }
    window.speechSynthesis?.cancel();
    setNote("");
    setRecording(true);
    cancel.current = listen(Recognizer, onDraft, (text) => {
      setNote(text);
      setRecording(false);
    });
  }
  return (
    <span className="dictate">
      <button
        type="button"
        className="voice-button"
        disabled={disabled}
        onClick={toggle}
        aria-label={recording ? "Stop listening" : "Dictate order"}
        aria-pressed={recording}
        title="Dictate a draft with your browser. Review it before sending."
      >
        {recording ? <Square size={16} /> : <Mic size={20} />}
      </button>
      {(recording || note) && (
        <span role="status" className="voice-note">
          {recording ? "Listening… Review the text before sending." : note}
        </span>
      )}
    </span>
  );
}

export function Replay({ line }) {
  const [playing, setPlaying] = useState(false);
  const active = useRef(false);
  const voice = window.speechSynthesis;
  function stop() {
    if (active.current) voice.cancel();
    active.current = false;
    setPlaying(false);
  }
  useEffect(
    () => () => {
      if (active.current) voice.cancel();
    },
    [voice],
  );
  if (!voice || !window.SpeechSynthesisUtterance || !line?.kind || line.user)
    return null;
  function play() {
    if (playing) {
      stop();
      return;
    }
    active.current = true;
    setPlaying(true);
    readReply(voice, window.SpeechSynthesisUtterance, line, () => {
      active.current = false;
      setPlaying(false);
    });
  }
  return (
    <button
      type="button"
      onClick={play}
      className="replay"
      aria-pressed={playing}
    >
      {playing ? <Square size={13} /> : <Volume2 size={16} />}
      {playing ? "Stop reading" : "Read aloud"}
    </button>
  );
}
