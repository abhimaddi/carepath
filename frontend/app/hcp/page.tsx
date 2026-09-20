"use client";
import { useEffect, useRef, useState } from "react";
import Chrome from "@/components/chrome";
import { api, ApiError } from "@/lib/api";
type Item = {
  id: string;
  status: string;
  context: Record<string, unknown>;
};
export default function HCP() {
  const [items, setItems] = useState<Item[]>([]),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(true),
    [busy, setBusy] = useState<string | null>(null);
  const [signIn, setSignIn] = useState(false);
  const generation = useRef(0);
  const acting = useRef(false);
  async function load() {
    if (acting.current) return;
    const version = ++generation.current;
    const receipt = new URLSearchParams(window.location.search).get("receipt");
    try {
      const result = await api<Item[]>("/hcp/consultations" + (receipt ? `?receipt=${encodeURIComponent(receipt)}` : ""));
      if (version === generation.current) { setItems(result); setSignIn(false); }
    } catch (e) {
      if (version === generation.current) {
        if (e instanceof ApiError && e.status === 401) { setSignIn(true); setItems([]); }
        else setError((e as Error).message);
      }
    } finally {
      if (version === generation.current) setLoading(false);
    }
  }
  useEffect(() => {
    const canonical = process.env.NEXT_PUBLIC_SPECIALIST_INBOX_URL;
    if (canonical && new URL(canonical).origin !== window.location.origin) {
      window.location.replace(canonical + window.location.search);
      return;
    }
    load();
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, []);
  async function respond(id: string, status: string) {
    if (acting.current) return;
    acting.current = true;
    generation.current++;
    setBusy(id);
    setError("");
    try {
      await api(`/hcp/consultations/${id}`, {
        method: "POST",
        body: JSON.stringify({
          status,
          response:
            status === "completed"
              ? "Synthetic specialist input is ready for the treating clinician."
              : null,
        }),
      });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      acting.current = false;
      setBusy(null);
      await load();
    }
  }
  return (
    <Chrome status="Synthetic HCP inbox">
      <div className="intro">
        <h1>Specialist requests</h1>
        <p className="muted">
          Human acknowledgement and response for synthetic specialist consultations.
        </p>
      </div>
      {signIn && <p role="status">Open Specialist Inbox from CarePath Network to sign in.</p>}
      {loading && <p role="status">Loading specialist requests…</p>}
      {error && <p role="alert" className="error">{error} <button onClick={() => { setError(""); load(); }}>Retry</button></p>}
      {items.map((i) => (
        <section className="card" key={i.id} style={{ marginBottom: 16 }}>
          <h2>Clinician-authorized consultation</h2>
          <p>{String(i.context.request)}</p>
          <p className="muted">
            {i.status} · Receipt {i.id}
          </p>
          {i.status === "accepted" && <p role="status">
            Acknowledgement saved. Wait for Network to show acknowledged, then submit synthetic input.
          </p>}
          {i.status === "completed" && <p role="status">Specialist input submitted. CarePath will update through the recorded workflow.</p>}
          <div className="actions">
            <button
              className="primary"
              disabled={!!busy || !!error || i.status !== "received"}
              onClick={() => respond(i.id, "accepted")}
            >
              Acknowledge
            </button>
            <button
              className="primary"
              disabled={!!busy || !!error || i.status !== "accepted"}
              onClick={() => respond(i.id, "completed")}
            >
              Submit synthetic input
            </button>
          </div>
        </section>
      ))}
      {!loading && !signIn && !error && !items.length && <p>No consultation requests yet.</p>}
    </Chrome>
  );
}
