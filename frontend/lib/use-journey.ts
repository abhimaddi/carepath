"use client";
import { useEffect, useState } from "react";
import { API, api, Snapshot, ApiError } from "./api";
export function useJourney(id: string) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null),
    [connection, setConnection] = useState("Connecting"),
    [error, setError] = useState("");
  useEffect(() => {
    let stream: EventSource | undefined;
    let cancelled = false;
    async function connect() {
      try {
        const token = new URLSearchParams(location.hash.slice(1)).get("token");
        if (token) {
          await api(`/auth/patient/${id}`, {
            method: "POST",
            body: JSON.stringify({ token }),
          });
          history.replaceState(null, "", location.pathname);
        }
        try {
          const initial = await api<Snapshot>(`/journeys/${id}`);
          if (cancelled) return;
          setSnapshot(initial);
        } catch (e) {
          if (!(e instanceof ApiError) || e.status !== 503)
            throw e; /* SSE supplies a seeded snapshot. */
        }
        if (cancelled) return;
        stream = new EventSource(`${API}/api/v1/journeys/${id}/live`, {
          withCredentials: true,
        });
        stream.onopen = () => setConnection("Live");
        stream.onerror = () => setConnection("Reconnecting");
        stream.addEventListener("journey.updated", (event) => {
          const next: Snapshot = JSON.parse((event as MessageEvent).data);
          setSnapshot((old) =>
            !old || next.run_id !== old.run_id || next.revision > old.revision
              ? next
              : old,
          );
          setConnection("Live");
        });
        stream.addEventListener("journey.archived", () => {
          setConnection("Visit archived");
          stream?.close();
        });
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
    }
    connect();
    return () => {
      cancelled = true;
      stream?.close();
    };
  }, [id]);
  return { snapshot, connection, error };
}
