"use client";
import { useState, useEffect, useCallback } from "react";
import Chrome from "./chrome";
import { api, Snapshot } from "@/lib/api";
type State = {
  revision: number;
  allowed_actions: string[];
  patient_url: string;
  snapshot: Snapshot;
  commands: {
    id: string;
    action: string;
    state: string;
    error: string | null;
  }[];
};
const actions = [
  "complete_check_in",
  "complete_triage",
  "start_evaluation",
  "complete_evaluation",
  "order_bloodwork",
  "collect_sample",
  "start_processing",
  "complete_bloodwork",
  "order_ct",
  "start_ct",
  "complete_ct",
  "publish_imaging_report",
  "authorize_consultation",
  "begin_follow_up",
  "complete_follow_up",
  "begin_discharge",
  "complete_discharge",
];
export default function Staff({ id }: { id?: string }) {
  const [token, setToken] = useState(""),
    [state, setState] = useState<State | null>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [logged, setLogged] = useState(false);
  const refresh = useCallback(async () => {
    if (id) {
      try {
        setState(await api<State>(`/staff/encounters/${id}`));
        setLogged(true);
      } catch (e) {
        setError((e as Error).message);
      }
    }
  }, [id]);
  useEffect(() => {
    refresh();
    const timer = setInterval(() => {
      if (id && logged) refresh();
    }, 2000);
    return () => clearInterval(timer);
  }, [refresh, id, logged]);
  async function login() {
    try {
      await api("/auth/staff", {
        method: "POST",
        body: JSON.stringify({ token }),
      });
      setToken("");
      setLogged(true);
      setError("");
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function reset(preset: string) {
    setBusy(true);
    try {
      const r = await api<{ staff_url: string }>("/staff/demo/reset", {
        method: "POST",
        body: JSON.stringify({ preset }),
      });
      location.href = r.staff_url;
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function act(action: string) {
    if (!state) return;
    setBusy(true);
    setError("");
    try {
      await api(`/staff/encounters/${id}/actions`, {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ action, expected_revision: state.revision }),
      });
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Chrome status="Staff simulator">
      <div className="intro">
        <span className="eyebrow">Synthetic healthcare events</span>
        <h1>Move care forward.</h1>
        <p className="muted">
          Every action writes to FHIR. Patient progress arrives through the
          webhook pipeline.
        </p>
      </div>
      {error && <p className="error">{error}</p>}
      {!logged ? (
        <div className="card">
          <label>
            Staff access token{" "}
            <input
              className="field"
              type="password"
              value={token}
              onChange={(e) => setToken(e.target.value)}
            />
          </label>
          <button className="primary" onClick={login}>
            Sign in
          </button>
        </div>
      ) : (
        <>
          <div className="actions" style={{ marginBottom: 24 }}>
            <button
              className="action"
              disabled={busy}
              onClick={() => reset("triage-ready")}
            >
              New triage-ready visit
            </button>
            <button
              className="action"
              disabled={busy}
              onClick={() => reset("check-in")}
            >
              New visit at check-in
            </button>
          </div>
          {state && (
            <>
              <nav className="nav">
                <a target="_blank" rel="noreferrer" href={state.patient_url}>
                  Open Maya’s private patient view ↗
                </a>
                <a href={`/network/${id}`}>Agent network</a>
                <span>Revision {state.revision}</span>
              </nav>
              <div className="staff-actions">
                {actions.map((a) => (
                  <button
                    key={a}
                    disabled={busy || !state.allowed_actions.includes(a)}
                    title={
                      state.allowed_actions.includes(a)
                        ? "Write FHIR event"
                        : "Prerequisites not met or already completed"
                    }
                    onClick={() => act(a)}
                  >
                    {a.replaceAll("_", " ")}
                  </button>
                ))}
              </div>
              <section className="card" style={{ marginTop: 24 }}>
                <h2>Command trace</h2>
                {state.commands.length ? (
                  state.commands.map((c) => (
                    <div className="list-row" key={c.id}>
                      <strong>{c.action.replaceAll("_", " ")}</strong>
                      <p className="muted">
                        {c.state} · {c.id}
                      </p>
                      {c.error && <p>{c.error}</p>}
                    </div>
                  ))
                ) : (
                  <p className="muted">No staff commands yet.</p>
                )}
              </section>
            </>
          )}
        </>
      )}
    </Chrome>
  );
}
