"use client";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError, Snapshot } from "@/lib/api";
import type { components } from "@/lib/api-types";
type Answer = components["schemas"]["AdvocateAnswer"];
type Message = {
  role: "patient" | "advocate";
  text: string;
  revision?: number;
  fallback?: boolean;
  supporting_node_ids?: string[];
};
const prompts = [
  "What am I waiting for?",
  "Why am I waiting?",
  "What happens next?",
  "Do I need to do anything?",
];
export default function AskCarePath({
  id,
  snapshot,
}: {
  id: string;
  snapshot: Snapshot;
}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const revision = useRef(snapshot.revision);
  const generation = useRef(0);
  const inFlight = useRef(false);
  revision.current = snapshot.revision;
  useEffect(() => {
    generation.current += 1;
    setMessages([]);
    setQuestion("");
    setError("");
    setBusy(false);
    inFlight.current = false;
    return () => {
      generation.current += 1;
    };
  }, [id]);
  async function send(text: string) {
    const trimmed = text.trim();
    if (!trimmed || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    const attempt = generation.current;
    const askedRevision = revision.current;
    setMessages((old) => [...old, { role: "patient", text: trimmed }]);
    setQuestion("");
    try {
      const result = await api<Answer>(`/journeys/${id}/ask`, {
        method: "POST",
        body: JSON.stringify({
          question: trimmed,
          journey_revision: askedRevision,
          history: messages.slice(-6).map((m) => ({
            role: m.role, text: m.text, supporting_node_ids: m.supporting_node_ids ?? [],
          })),
        }),
      });
      if (attempt !== generation.current) return;
      if (result.revision !== revision.current) {
        setError(
          "Your journey updated while I was answering. Ask again for the latest status.",
        );
        setQuestion(trimmed);
        return;
      }
      setMessages((old) => [
        ...old,
        {
          role: "advocate",
          text: result.answer,
          revision: result.revision,
          fallback: result.fallback,
          supporting_node_ids: result.supporting_node_ids,
        },
      ]);
    } catch (e) {
      if (attempt !== generation.current) return;
      setError(
        e instanceof ApiError && e.status === 409
          ? "Your journey has updated. Ask again for the latest status."
          : "CarePath could not answer right now. Your journey remains available; try again or ask your care team.",
      );
      setQuestion(trimmed);
    } finally {
      if (attempt === generation.current) {
        inFlight.current = false;
        setBusy(false);
      }
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    void send(question);
  }
  return (
    <section className="card ask-carepath" aria-labelledby="ask-title">
      <h2 id="ask-title">Ask CarePath</h2>
      <p className="muted">
        {snapshot.encounter_status === "finished"
          ? "Ask about your completed visit or saved discharge instructions. I can explain what is recorded, but cannot add medical advice."
          : "Ask about any step in your journey, or ask me to explain an answer more simply. Your care team can explain medical results and treatment."}
      </p>
      <div className="ask-prompts" aria-label="Conversation starters">
        {(snapshot.encounter_status === "finished" ? [
          "What happened during my visit?",
          "What did they tell me to do at home?",
          "When should I follow up?",
          "What medications are listed in my discharge instructions?",
          "What warning signs did they tell me to watch for?",
        ] : prompts).map((p) => (
          <button
            type="button"
            className="action"
            key={p}
            disabled={busy}
            onClick={() => void send(p)}
          >
            {p}
          </button>
        ))}
      </div>
      <div
        className="ask-messages"
        role="log"
        aria-live="polite"
        aria-label="Conversation with CarePath"
      >
        {!messages.length && (
          <p className="ask-message advocate">
            What would you like to understand about your visit? I can explain
            what is recorded, and I’ll tell you when something isn’t known.
          </p>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`ask-message ${m.role}`}>
            <strong>{m.role === "patient" ? "You" : "CarePath"}</strong>
            <p>{m.text}</p>
            {m.revision !== undefined && (
              <small>
                {m.revision < snapshot.revision
                  ? "Earlier answer · your journey has since updated"
                  : "Based on your current recorded journey"}
                {m.fallback ? " · basic explanation" : ""}
              </small>
            )}
          </div>
        ))}
        {busy && <p role="status">Checking your recorded journey…</p>}
      </div>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <form onSubmit={submit} className="ask-form">
        <label htmlFor="carepath-question">Your question</label>
        <textarea
          id="carepath-question"
          className="field"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={1000}
          rows={3}
          placeholder="What would you like to know?"
          disabled={busy}
        />
        <button
          type="submit"
          className="primary"
          disabled={busy || !question.trim()}
        >
          Send question
        </button>
      </form>
      <p className="status-note">
        Each answer uses your latest recorded journey. Recent messages may be sent to the configured explanation provider to understand follow-ups. This conversation is not sent to your care team. CarePath cannot provide
        medical advice or emergency assistance.
      </p>
    </section>
  );
}
