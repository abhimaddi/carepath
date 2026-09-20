"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Snapshot } from "@/lib/api";
import {
  completedVisit,
  dischargeSlides,
  regionLabels,
  type DischargeState,
} from "@/lib/discharge";
import BodyRegion from "./body-region";
import s from "./discharge.module.css";

export function CompletedVisit({ snapshot }: { snapshot: Snapshot }) {
  const nodes = completedVisit(snapshot);
  return (
    <div>
      <p className="muted">
        The steps recorded as completed during your visit. This shows activity,
        not test findings.
      </p>
      <ol className={s.journey} aria-label="Completed visit">
        {nodes.map((node) => (
          <li key={node.key}>
            <span aria-hidden="true">✓</span>
            <div>
              <strong>{node.label}</strong>
              {!!node.dependencies.length && (
                <small>
                  After{" "}
                  {node.dependencies
                    .map((key) => nodes.find((n) => n.key === key)?.label)
                    .join(" + ")}
                </small>
              )}
            </div>
          </li>
        ))}
      </ol>
      {!nodes.length && <p>No confirmed completed milestones are available.</p>}
    </div>
  );
}
export default function Discharge({
  id,
  snapshot,
}: {
  id: string;
  snapshot: Snapshot;
}) {
  const [data, setData] = useState<DischargeState | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [opened, setOpened] = useState(false);
  const [index, setIndex] = useState(0);
  const inFlight = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const load = useCallback(async () => {
    const saved = await api<DischargeState>(`/journeys/${id}/discharge`);
    setData(saved);
    return saved;
  }, [id]);
  useEffect(() => {
    let cancelled = false;
    setData(null);
    setOpened(false);
    setIndex(0);
    setError("");
    api<DischargeState>(`/journeys/${id}/discharge`)
      .then((saved) => {
        if (!cancelled) setData(saved);
      })
      .catch(() => {
        if (!cancelled)
          setError(
            "We couldn't load your saved instructions. Try loading them again.",
          );
      });
    return () => {
      cancelled = true;
    };
  }, [id, snapshot.discharge_source_version]);
  useEffect(() => {
    if (!data?.generating) return;
    const timer = setInterval(() => {
      void load().catch(() =>
        setError(
          "Connection interrupted. Your accepted instructions remain saved.",
        ),
      );
    }, 2000);
    return () => clearInterval(timer);
  }, [data?.generating, load]);
  useEffect(() => {
    if (opened) heading.current?.focus();
  }, [index, opened]);
  async function generate(saved: DischargeState) {
    return api<DischargeState>(`/journeys/${id}/discharge/generate`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ source_fingerprint: saved.source_fingerprint }),
    });
  }
  async function build() {
    if (inFlight.current || !data) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    let saved = data;
    try {
      if (!saved.source_type) {
        // Stop showing the paste form while acceptance is uncertain.
        setData(null);
        saved = await api<DischargeState>(`/journeys/${id}/discharge/source`, {
          method: "POST",
          body: JSON.stringify({ text }),
        });
        setData(saved);
      }
      const result = await generate(saved);
      setData(result);
      if (result.status === "ready") {
        setOpened(true);
        setIndex(0);
      }
    } catch {
      setError(
        "The connection was interrupted. Checking your saved instructions; you don't need to paste them again after acceptance.",
      );
      try {
        await load();
      } catch {
        setData(null);
      }
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }
  const slides = data?.guide ? dischargeSlides(data.guide) : [];
  const slide = slides[Math.min(index, Math.max(0, slides.length - 1))];
  return (
    <section className={s.panel} aria-label="Post-discharge CarePath">
      <div className="eyebrow">After your visit</div>
      <h2>Your visit is complete</h2>
      <p>Let’s make sure you understand what happened and what comes next.</p>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {!data ? (
        <div role="status">
          <p>
            {busy
              ? "Saving your instructions…"
              : "Loading saved discharge instructions…"}
          </p>
          {!busy && (
            <button
              className="action"
              onClick={() =>
                void load()
                  .then(() => setError(""))
                  .catch(() =>
                    setError(
                      "Still unable to load. Your accepted instructions remain saved.",
                    ),
                  )
              }
            >
              Load saved instructions
            </button>
          )}
        </div>
      ) : !data.source_type ? (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void build();
          }}
        >
          <h3>Add your discharge instructions</h3>
          <label htmlFor="discharge-text">
            Paste the instructions you received from your care team when you
            left the hospital.
          </label>
          <textarea
            id="discharge-text"
            className="field"
            rows={8}
            maxLength={16000}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Paste discharge instructions here…"
            required
            disabled={busy}
          />
          <p className="status-note">
            CarePath will organize and explain only the information you provide.
            It won’t diagnose or add new medical instructions.
          </p>
          <button className="primary" disabled={busy || !text.trim()}>
            Build my discharge guide →
          </button>
        </form>
      ) : (
        <>
          <p className="status-note">
            {data.source_type === "fhir"
              ? "Source: recorded hospital discharge instructions"
              : "Source: instructions you provided"}
          </p>
          {data.source_type === "fhir" && data.patient_text_saved && (
            <p className="status-note">
              Your previously pasted text is preserved. The guide now uses the
              hospital’s recorded instructions.
            </p>
          )}
          {data.status !== "ready" ? (
            <div role="status">
              <p>
                {data.error ||
                  (data.generating || busy
                    ? "Your instructions are saved. Building your guide…"
                    : "Your discharge instructions are saved and ready to organize.")}
              </p>
              <button
                className="primary"
                disabled={busy || data.generating}
                onClick={() => void build()}
              >
                {data.status === "failed"
                  ? "Try again"
                  : "Build my discharge guide →"}
              </button>
            </div>
          ) : !opened ? (
            <button
              className="primary"
              onClick={() => {
                setOpened(true);
                setIndex(0);
              }}
            >
              View my discharge guide →
            </button>
          ) : (
            slide && (
              <div className={s.story}>
                <div className={s.progress} aria-label="Guide progress">
                  {slides.map((item, i) => (
                    <button
                      key={i}
                      aria-label={`Go to screen ${i + 1}: ${item.title}`}
                      aria-current={i === index ? "step" : undefined}
                      onClick={() => setIndex(i)}
                    />
                  ))}
                </div>
                <article aria-live="polite">
                  <h3 ref={heading} tabIndex={-1}>
                    {slide.title}
                  </h3>
                  {slide.kind === "journey" ? (
                    <CompletedVisit snapshot={snapshot} />
                  ) : (
                    <>
                      {slide.kind === "region" && (
                        <>
                          <BodyRegion region={slide.item.region} />
                          <h4>{regionLabels[slide.item.region]}</h4>
                        </>
                      )}
                      <p className={s.explanation}>{slide.item.text}</p>
                      <details>
                        <summary>See the supporting instruction</summary>
                        <blockquote>{slide.item.source_quote}</blockquote>
                      </details>
                    </>
                  )}
                </article>
                <div className={s.controls}>
                  <button
                    className="action"
                    disabled={index === 0}
                    onClick={() => setIndex((i) => i - 1)}
                  >
                    ← Back
                  </button>
                  <span aria-live="polite">
                    {index + 1} of {slides.length}
                  </span>
                  {index < slides.length - 1 ? (
                    <button
                      className="action"
                      onClick={() => setIndex((i) => i + 1)}
                    >
                      Next →
                    </button>
                  ) : (
                    <a className="action" href={`/patient/${id}/explanation`}>
                      Ask CarePath →
                    </a>
                  )}
                </div>
              </div>
            )
          )}
          <details className={s.original}>
            <summary>Read original discharge instructions</summary>
            <p>{data.source_text}</p>
          </details>
        </>
      )}
      <details className={s.original}>
        <summary>Your completed journey</summary>
        <CompletedVisit snapshot={snapshot} />
      </details>
      <p className="status-note">
        CarePath organizes your recorded information. It does not add medical
        advice. Ask your care team about anything unclear.
      </p>
      <a className="action" href={`/patient/${id}/explanation`}>
        Ask CarePath
      </a>
    </section>
  );
}
