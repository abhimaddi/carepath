"use client";
import { useEffect, useState } from "react";
import Chrome from "@/components/chrome";
import { api } from "@/lib/api";
type Item = {
  id: string;
  status: string;
  case_token: string;
  context: Record<string, unknown>;
};
export default function HCP() {
  const [items, setItems] = useState<Item[]>([]),
    [error, setError] = useState("");
  async function load() {
    try {
      setItems(await api<Item[]>("/hcp/consultations"));
    } catch (e) {
      setError((e as Error).message);
    }
  }
  useEffect(() => {
    load();
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, []);
  async function respond(id: string, status: string) {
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
      load();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <Chrome status="Synthetic HCP inbox">
      <div className="intro">
        <h1>Specialist requests</h1>
        <p className="muted">
          Human acknowledgement and response. Sign in through the staff page
          first.
        </p>
      </div>
      {error && <p className="error">{error}</p>}
      {items.map((i) => (
        <section className="card" key={i.id} style={{ marginBottom: 16 }}>
          <h2>Clinician-authorized consultation</h2>
          <p>{String(i.context.request)}</p>
          <p className="muted">
            {i.status} · Case {i.case_token.slice(0, 8)}
          </p>
          <div className="actions">
            <button
              className="primary"
              disabled={i.status !== "received"}
              onClick={() => respond(i.id, "accepted")}
            >
              Acknowledge
            </button>
            <button
              className="primary"
              disabled={i.status !== "accepted"}
              onClick={() => respond(i.id, "completed")}
            >
              Submit synthetic input
            </button>
          </div>
        </section>
      ))}
      {!items.length && <p>No consultation requests yet.</p>}
    </Chrome>
  );
}
