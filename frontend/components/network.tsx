"use client";
import { useEffect, useState } from "react";
import Chrome from "./chrome";
import { specialistInboxHref } from "@/lib/specialist-inbox";
import { api } from "@/lib/api";
type Network = {
  mode: string;
  identities: string[];
  interactions: {
    id: string;
    stage: string;
    data: Record<string, unknown>;
    mode: string;
    created_at: string;
  }[];
};
export default function Network({ id }: { id: string }) {
  const [data, setData] = useState<Network | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    const load = () =>
      api<Network>(`/network/encounters/${id}`)
        .then(setData)
        .catch((e) => setError(e.message));
    load();
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, [id]);
  async function openInbox(event: React.MouseEvent<HTMLAnchorElement>) {
    if (!process.env.NEXT_PUBLIC_SPECIALIST_INBOX_URL || !inboxHref) return;
    event.preventDefault();
    const target = "carepath-specialist-inbox";
    const opened = window.open("", target);
    if (!opened) { setError("Allow pop-ups to open the Specialist inbox."); return; }
    try {
      const receipt = new URL(inboxHref).searchParams.get("receipt");
      const { ticket } = await api<{ ticket: string }>("/hcp/session", {
        method: "POST", body: JSON.stringify({ receipt }),
      });
      const form = document.createElement("form");
      form.method = "POST";
      form.action = new URL("/hcp/api/v1/auth/session", inboxHref).href;
      form.target = target;
      const input = document.createElement("input");
      input.type = "hidden"; input.name = "ticket"; input.value = ticket;
      form.appendChild(input); document.body.appendChild(form);
      form.submit(); form.remove();
    } catch { opened.close(); setError("Unable to open Specialist inbox. Check your staff sign-in and try again."); }
  }
  const inboxHref = specialistInboxHref(data?.interactions || []);
  return (
    <Chrome status={data?.mode || "Connecting"}>
      <div className="intro">
        <span className="eyebrow">Agent coordination</span>
        <h1>From care need to connection.</h1>
        <p className="muted">
          Discovery → verification → communication. Only recorded events appear
          here.
        </p>
      </div>
      {inboxHref && (
        <div className="actions">
          <a className="action" href={inboxHref} onClick={openInbox}>Open Specialist Inbox →</a>
        </div>
      )}
      {error && <p className="error">{error}</p>}
      <section className="card">
        {data?.identities.map((i) => (
          <p key={i}>{i}</p>
        ))}
        {!data?.interactions.length ? (
          <p className="muted">
            No agent interactions recorded. Live integration may require
            configuration.
          </p>
        ) : (
          data.interactions.map((i) => (
            <div className="list-row" key={i.id}>
              <strong>{i.stage}</strong>
              <p className="muted">
                {new Date(i.created_at).toLocaleTimeString()} · {i.mode}
              </p>
              <pre style={{ whiteSpace: "pre-wrap", fontSize: 12 }}>
                {JSON.stringify(i.data, null, 2)}
              </pre>
            </div>
          ))
        )}
      </section>
    </Chrome>
  );
}
