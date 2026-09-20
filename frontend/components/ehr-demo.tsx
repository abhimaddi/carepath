"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Check,
  ExternalLink,
  FileJson,
  Hospital,
  RotateCcw,
} from "lucide-react";
import { api, ApiError, Snapshot } from "@/lib/api";
import type { components } from "@/lib/api-types";
import {
  nextHospitalEvent,
  recordedActivity,
  HospitalEvent,
} from "@/lib/ehr-events";
import s from "./ehr-demo.module.css";

type StaffState = {
  revision: number;
  allowed_actions: string[];
  patient_url: string;
  snapshot: Snapshot;
};
type Command = {
  id: string;
  state: string;
  references: string[];
  error: string | null;
};
type Delivery = { command: Command; event: HospitalEvent; baseline: number };
const words = (text: string) => text.replaceAll("_", " ").replaceAll("-", " ");

export default function EhrDemo() {
  const [id, setId] = useState<string | null>(null);
  const [destination, setDestination] = useState("FHIR server");
  const [state, setState] = useState<StaffState | null>(null);
  const [logged, setLogged] = useState(false),
    [loading, setLoading] = useState(true);
  const [token, setToken] = useState(""),
    [error, setError] = useState("");
  const [busy, setBusy] = useState(false),
    [connected, setConnected] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false),
    [resetNotice, setResetNotice] = useState(false);
  const [delivery, setDelivery] = useState<Delivery | null>(null);
  const generation = useRef(0);

  const loadCurrent = useCallback(async () => {
    setLoading(true);
    try {
      const current = await api<components["schemas"]["DemoCurrent"]>(
        "/staff/demo/current",
      );
      setLogged(true);
      setId(current.encounter_id);
      setDestination(current.fhir_destination);
      setError("");
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setLogged(false);
      else setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    void loadCurrent();
  }, [loadCurrent]);
  useEffect(() => {
    if (!id || !logged) return;
    const gen = ++generation.current;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const result = await api<StaffState>(`/staff/encounters/${id}`);
        if (!cancelled && generation.current === gen) {
          setState(result);
          setConnected(true);
        }
      } catch (e) {
        if (!cancelled && generation.current === gen) {
          setConnected(false);
          setError((e as Error).message);
        }
      } finally {
        if (!cancelled) timer = setTimeout(poll, 1500);
      }
    }
    void poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [id, logged]);
  const commandId = delivery?.command.id;
  const commandState = delivery?.command.state;
  useEffect(() => {
    if (!commandId || commandState === "projected" || commandState === "failed")
      return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const result = await api<Command>(`/staff/commands/${commandId}`);
        if (!cancelled)
          setDelivery((previous) =>
            previous && previous.command.id === commandId
              ? { ...previous, command: result }
              : previous,
          );
      } catch {
        /* Keep the last confirmed receipt; never invent delivery. */
      } finally {
        if (!cancelled) timer = setTimeout(poll, 1000);
      }
    }
    void poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [commandId, commandState]);

  const snapshot = state?.snapshot;
  const ready = !!snapshot?.revision;
  const next = ready
    ? nextHospitalEvent(state!.allowed_actions, snapshot!.nodes)
    : undefined;
  const written =
    !!delivery &&
    ["fhir_committed", "projected"].includes(delivery.command.state);
  const projected =
    delivery?.command.state === "projected" &&
    (state?.revision ?? 0) > delivery.baseline;
  const pending =
    !!delivery && !projected && delivery.command.state !== "failed";
  const consult = snapshot?.nodes?.find((n) => n.key === "consultation");
  const authorized =
    snapshot?.journey_context?.nodes?.find((n) => n.key === "consultation")
      ?.order_recorded === true;
  const imagingReady = snapshot?.nodes?.some(
    (n) => n.key === "imaging_report" && n.status === "completed",
  );
  const eligible =
    authorized && imagingReady && consult?.status !== "cancelled";

  async function login(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/auth/staff", {
        method: "POST",
        body: JSON.stringify({ token }),
      });
      setToken("");
      await loadCurrent();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function reset() {
    setBusy(true);
    setError("");
    try {
      const result = await api<{ encounter_id: string }>("/staff/demo/reset", {
        method: "POST",
        body: JSON.stringify({ preset: "triage-ready" }),
      });
      generation.current++;
      setState(null);
      setConnected(false);
      setDelivery(null);
      setId(result.encounter_id);
      setConfirmReset(false);
      setResetNotice(true);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function record() {
    if (!next || !state || !id || pending) return;
    setBusy(true);
    setError("");
    try {
      const result = await api<{ command_id: string; state: string }>(
        `/staff/encounters/${id}/actions`,
        {
          method: "POST",
          headers: { "Idempotency-Key": crypto.randomUUID() },
          body: JSON.stringify({
            action: next.action,
            expected_revision: state.revision,
          }),
        },
      );
      setDelivery({
        command: {
          id: result.command_id,
          state: result.state,
          references: [],
          error: null,
        },
        event: next,
        baseline: state.revision,
      });
    } catch (e) {
      setError(
        `${(e as Error).message}. Check the Staff command trace before retrying an unconfirmed write.`,
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className={s.page}>
      <header className={s.header}>
        <div className={s.brand}>
          <Hospital size={28} strokeWidth={1.7} />
          <div>
            <strong>Demo Hospital EHR</strong>
            <span>Synthetic clinical record</span>
          </div>
        </div>
        <div className={s.headerRight}>
          <span className={s.connection} data-connected={connected}>
            FHIR <i />
            {connected ? "Connected" : "Not confirmed"}
          </span>
          <a href={id ? `/staff/${id}` : "/staff"}>
            Staff tools <ExternalLink size={13} />
          </a>
        </div>
      </header>
      <div className={s.content}>
        <div className={s.explainer}>
          <strong>External hospital system</strong>
          <span>
            This demo EHR writes synthetic FHIR resources to Medplum. CarePath
            independently reacts through its FHIR integration.
          </span>
        </div>
        {error && (
          <div className={s.error} role="alert">
            {error}{" "}
            <button
              onClick={() => {
                setState(null);
                setDelivery(null);
                void loadCurrent();
              }}
            >
              Reload current visit
            </button>
          </div>
        )}
        {loading ? (
          <p className={s.empty}>Connecting to the current demo encounter…</p>
        ) : !logged ? (
          <form onSubmit={login} className={s.login}>
            <p className={s.kicker}>Presenter access</p>
            <h1>Open the hospital record</h1>
            <p>
              Use the existing staff access token. It stays separate from the
              patient’s private session.
            </p>
            <label>
              Staff access token
              <input
                type="password"
                autoComplete="off"
                value={token}
                onChange={(e) => setToken(e.target.value)}
                required
              />
            </label>
            <button className={s.primary} disabled={busy}>
              Sign in <ArrowRight size={17} />
            </button>
          </form>
        ) : (
          <>
            <section className={s.patient}>
              <div>
                <span className={s.kicker}>
                  Emergency Department · Synthetic patient
                </span>
                <h1>{snapshot?.patient_display_name || "Maya Patel"}</h1>
                <p>
                  {ready
                    ? words(snapshot!.encounter_status)
                    : id
                      ? "Loading encounter"
                      : "No active encounter"}{" "}
                  <span className={s.separator}>/</span> Encounter{" "}
                  <code>{id?.slice(0, 8) || "—"}</code>
                </p>
              </div>
              <div className={s.links}>
                {ready && (
                  <a
                    className={s.patientLink}
                    href={state!.patient_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open private patient view <ExternalLink size={15} />
                  </a>
                )}
                <button
                  className={s.secondary}
                  onClick={() => setConfirmReset(true)}
                  disabled={busy}
                >
                  <RotateCcw size={14} /> Reset Demo
                </button>
              </div>
            </section>
            {confirmReset && (
              <div className={s.notice} role="alert">
                <div>
                  <strong>Start a new triage-ready visit?</strong>
                  <p>
                    Check-in will be complete. Reset creates a new encounter and
                    private patient link; reopen the patient tab afterward. The
                    previous visit is archived.
                  </p>
                </div>
                <button
                  className={s.secondary}
                  onClick={() => setConfirmReset(false)}
                  disabled={busy}
                >
                  Cancel
                </button>
                <button className={s.primary} onClick={reset} disabled={busy}>
                  {busy ? "Creating visit…" : "Reset to triage"}
                </button>
              </div>
            )}
            {resetNotice && (
              <div className={s.notice} role="status">
                <div>
                  <strong>New demo visit created.</strong>
                  <p>
                    Open the private patient view above in a separate tab.
                    Previously open patient tabs belong to the old visit.
                  </p>
                </div>
                <button
                  className={s.secondary}
                  onClick={() => setResetNotice(false)}
                >
                  Dismiss
                </button>
              </div>
            )}
            {!ready ? (
              <p className={s.empty}>
                {id
                  ? "Waiting for the initial FHIR-backed journey projection…"
                  : "Choose Reset Demo to create Maya’s synthetic encounter."}
              </p>
            ) : (
              <>
                <div className={s.grid}>
                  <section className={s.timeline}>
                    <h2 className={s.kicker}>Recorded activity</h2>
                    <ol>
                      {recordedActivity(snapshot!).map((node) => (
                        <li
                          key={node.key}
                          data-active={snapshot!.current_step === node.key}
                          data-completed={node.status === "completed"}
                        >
                          <span className={s.marker}>
                            {node.status === "completed" ? (
                              <Check size={13} />
                            ) : snapshot!.current_step === node.key ? (
                              <span />
                            ) : null}
                          </span>
                          <div>
                            <strong>{node.label}</strong>
                            <small>
                              {node.unknown
                                ? "Status unavailable"
                                : words(
                                    ["completed", "cancelled"].includes(
                                      node.status,
                                    )
                                      ? node.status
                                      : node.phase || node.status,
                                  )}
                            </small>
                          </div>
                        </li>
                      ))}
                    </ol>
                    <p className={s.timelineFoot}>
                      Recorded journey · revision {state!.revision}
                      <br />
                      Source:{" "}
                      {String(snapshot!.freshness.source || "unavailable")}
                    </p>
                  </section>
                  <div className={s.mainColumn}>
                    <section className={s.event}>
                      <div className={s.eventTop}>
                        <span className={s.kicker}>Next hospital event</span>
                        <span className={s.synthetic}>Synthetic event</span>
                      </div>
                      <h2>
                        {next?.title ||
                          (snapshot!.encounter_status === "finished"
                            ? "Encounter complete"
                            : eligible
                              ? "Waiting for specialist coordination"
                              : "Awaiting the next recorded action")}
                      </h2>
                      <p>
                        {next?.note ||
                          (eligible
                            ? "CarePath handles discovery, verification and the request. Specialist acknowledgement and response arrive separately."
                            : "There is no permitted hospital action at this time. The existing Staff tools remain available for inspection.")}
                      </p>
                      {next && (
                        <>
                          <div className={s.fhir}>
                            <FileJson size={23} />
                            <div>
                              <span className={s.kicker}>
                                FHIR event preview
                              </span>
                              <strong>{next.resource}</strong>
                              <code>status: {next.fields.status}</code>
                            </div>
                            <div className={s.destination}>
                              <span>Destination</span>
                              <strong>{destination}</strong>
                            </div>
                          </div>
                          <button
                            className={s.primary}
                            onClick={record}
                            disabled={busy || pending || !connected}
                            data-testid="record-event"
                          >
                            {busy
                              ? "Recording in EHR…"
                              : pending
                                ? "Waiting for CarePath projection…"
                                : "Record in EHR"}
                            <ArrowRight size={19} />
                          </button>
                          <details className={s.details}>
                            <summary>View FHIR fields</summary>
                            <p>
                              Sanitized preview of the existing transaction
                              action; related resources are written together. No
                              clinical values or credentials are shown.
                            </p>
                            <pre>
                              {JSON.stringify(
                                { resourceType: next.resource, ...next.fields },
                                null,
                                2,
                              )}
                            </pre>
                          </details>
                        </>
                      )}
                    </section>
                    {delivery && (
                      <section className={s.delivery} aria-live="polite">
                        <span className={s.kicker}>Event delivery</span>
                        <h3>{delivery.event.title}</h3>
                        <p data-done={written}>
                          <span>{written ? "✓" : "○"}</span>
                          {written
                            ? `FHIR transaction confirmed by ${destination}`
                            : "Awaiting FHIR write confirmation"}
                        </p>
                        <p data-done={projected}>
                          <span>{projected ? "✓" : "○"}</span>
                          {projected
                            ? `CarePath journey revision advanced from ${delivery.baseline} to ${state!.revision}`
                            : "Awaiting CarePath journey projection"}
                        </p>
                        <small>
                          The projection is independently committed by CarePath.
                          Patient delivery is visible in the separate patient
                          tab.
                        </small>
                        {delivery.command.error && (
                          <p className={s.error}>{delivery.command.error}</p>
                        )}
                      </section>
                    )}
                    <section
                      className={s.coordination}
                      data-eligible={eligible}
                    >
                      <div>
                        <span className={s.kicker}>CarePath coordination</span>
                        <h3>
                          {eligible
                            ? consult?.status === "completed"
                              ? "Specialist input received"
                              : "Preauthorized consultation is eligible"
                            : authorized
                              ? "Consultation authorized · awaiting imaging report"
                              : "Specialist consultation requires clinician authorization"}
                        </h3>
                        <p>
                          {eligible
                            ? `Recorded phase: ${words(consult?.phase || consult?.status || "pending")}. Open the live Network view for the recorded ANS interactions.`
                            : "A clinician’s order and an available imaging report must both be recorded before dispatch."}
                        </p>
                      </div>
                      <a
                        href={`/network/${id}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Open CarePath Network <ExternalLink size={15} />
                      </a>
                    </section>
                  </div>
                </div>
                <footer className={s.flow}>
                  <span>This EHR</span>
                  <ArrowRight size={14} />
                  <span>FHIR / Medplum</span>
                  <ArrowRight size={14} />
                  <span>Webhook</span>
                  <ArrowRight size={14} />
                  <span>Journey Engine + PostgreSQL</span>
                  <ArrowRight size={14} />
                  <span>SSE / Patient CarePath</span>
                </footer>
              </>
            )}
          </>
        )}
      </div>
    </main>
  );
}
