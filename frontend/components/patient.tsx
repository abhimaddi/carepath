"use client";
import {
  Check,
  ArrowRight,
  Clock3,
  ShieldCheck,
  MessageCircle,
  Users,
} from "lucide-react";
import AskCarePath from "./ask-carepath";
import Discharge from "./discharge";
import { isDischarged } from "@/lib/discharge";
import { useJourney } from "@/lib/use-journey";
import Chrome from "./chrome";
const phaseLabels: Record<string, string> = {
  ready: "Up next",
  requested: "Waiting",
  accepted: "Request acknowledged",
  "in-progress": "In progress",
  "sample-collected": "Sample collected",
  processing: "Processing",
  "awaiting-report": "Awaiting report",
  "request-sent": "Request sent",
  acknowledged: "Request acknowledged",
  "specialist-input-received": "Specialist input received",
};
export default function Patient({
  id,
  view = "journey",
}: {
  id: string;
  view?: string;
}) {
  const { snapshot: s, connection, error } = useJourney(id);
  if (!s)
    return (
      <Chrome status={connection}>
        <div className="loading">
          {error ? (
            <p className="error">{error}</p>
          ) : (
            <p>Connecting to your visit…</p>
          )}
        </div>
      </Chrome>
    );
  const current = s.nodes.find((n) => n.key === s.current_step),
    completed = s.nodes.filter((n) => n.status === "completed");
  const heading =
    s.current_status === "unavailable"
      ? "Status unavailable"
      : s.encounter_status === "finished"
        ? "Your visit is complete"
        : current?.label || "Your care team’s next update";
  const description =
    s.current_status === "unavailable"
      ? "Ask your care team for the latest update."
      : completed.length
        ? `${completed[completed.length - 1].label} is complete. We’ll update you when your care moves forward.`
        : "Your care team will update your progress as each step happens.";
  return (
    <Chrome
      status={
        s.freshness.integration_mode === "fixture"
          ? "Fixture · " + connection
          : connection
      }
    >
      <div className="intro">
        <div className="eyebrow">Your visit</div>
        <h1>Hello, {s.patient_display_name.split(" ")[0]}.</h1>
        <p className="muted">
          You’re in the right place to see what’s happening.
        </p>
      </div>
      <nav className="nav">
        <a href={`/patient/${id}`}>Your journey</a>
        <a href={`/patient/${id}/explanation`}>Ask CarePath</a>
        <a href={`/patient/${id}/team`}>Care team</a>
      </nav>
      {view === "team" ? (
        <section className="card">
          <h2>The people helping you</h2>
          {s.team.map((t, i) => (
            <div className="list-row" key={i}>
              <Users size={20} />
              <p>{String(t.name)}</p>
              <span className="muted">
                {String(t.role)} · {String(t.status)}
              </span>
            </div>
          ))}
        </section>
      ) : view === "explanation" ? (
        <AskCarePath id={id} snapshot={s} />
      ) : isDischarged(s) ? (
        <Discharge id={id} snapshot={s} />
      ) : (
        <>
          <div className="grid">
            <div>
              <section className="hero" aria-live="polite">
                <div className="hero-icon">
                  <Clock3 size={26} strokeWidth={1.5} />
                </div>
                <span className="pill">
                  {s.current_status === "in_progress"
                    ? "Happening now"
                    : "Your current step"}
                </span>
                <h2>{heading}</h2>
                <p style={{ fontSize: 14, maxWidth: 310 }}>{description}</p>
                <div className="instruction">
                  <ShieldCheck size={21} style={{ flexShrink: 0 }} />
                  <span>
                    {s.patient_action_required === false ? (
                      <>
                        <strong>No specific action is recorded for you.</strong>
                        <br />
                      </>
                    ) : null}
                    {s.patient_instruction ||
                      "Ask your care team for guidance."}
                  </span>
                </div>
              </section>
              <div className="actions">
                <a className="action" href={`/patient/${id}/explanation`}>
                  <MessageCircle size={18} />
                  Ask CarePath
                  <ArrowRight size={15} />
                </a>
                <a className="action" href={`/patient/${id}/explanation`}>
                  What happens next?
                  <ArrowRight size={15} />
                </a>
              </div>
            </div>
            <section className="card">
              <div className="card-title">
                <h2>Your journey</h2>
                <span className="eyebrow">Step by step</span>
              </div>
              <ol className="timeline">
                {s.nodes
                  .filter((n) => n.visible !== false)
                  .map((n) => (
                    <li
                      key={n.key}
                      className={
                        n.status === "completed"
                          ? "done"
                          : n.key === s.current_step
                            ? "current"
                            : "future"
                      }
                    >
                      <span className="dot">
                        {n.status === "completed" ? <Check size={13} /> : null}
                      </span>
                      <div>
                        <strong>{n.label}</strong>
                        <small>
                          {n.status === "completed"
                            ? "Complete"
                            : n.key === s.current_step
                              ? phaseLabels[n.phase || n.status] ||
                                n.status.replaceAll("_", " ")
                              : n.status === "not_started"
                                ? "Not yet recorded"
                                : n.status.replaceAll("_", " ")}
                        </small>
                      </div>
                    </li>
                  ))}
              </ol>
              <p className="status-note">
                Updates come from your care team’s recorded activity.
              </p>
            </section>
          </div>
          <p className="status-note">
            Last updated{" "}
            {new Date(s.updated_at).toLocaleTimeString([], {
              hour: "numeric",
              minute: "2-digit",
            })}{" "}
            · Your visit updates automatically
          </p>
        </>
      )}
    </Chrome>
  );
}
