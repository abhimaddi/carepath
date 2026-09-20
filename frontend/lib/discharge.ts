import type { Snapshot } from "./api";
import type { components } from "./api-types";
export type Guide = components["schemas"]["DischargeGuide"];
export type DischargeState = components["schemas"]["DischargeView"];
export type Region = components["schemas"]["BodyRegion"]["region"];
export const regionLabels: Record<Region, string> = {
  head: "Head",
  chest: "Chest",
  abdomen: "Abdomen",
  pelvis: "Pelvis",
  left_arm: "Left arm",
  right_arm: "Right arm",
  left_leg: "Left leg",
  right_leg: "Right leg",
  general: "Whole body",
};
export function isDischarged(snapshot: Pick<Snapshot, "encounter_status">) {
  return snapshot.encounter_status === "finished";
}
export function completedVisit(snapshot: Pick<Snapshot, "nodes">) {
  const recorded = snapshot.nodes.filter(
    (n) => n.status === "completed" && !n.unknown,
  );
  const keys = new Set(recorded.map((n) => n.key));
  const pending = [...recorded];
  const ordered: typeof recorded = [];
  while (pending.length) {
    const i = pending.findIndex((n) =>
      (n.dependencies || []).every(
        (d) => !keys.has(d) || ordered.some((p) => p.key === d),
      ),
    );
    // The engine supplies a DAG; retain observed events if malformed legacy data arrives.
    ordered.push(...pending.splice(i < 0 ? 0 : i, 1));
  }
  return ordered.map((n) => ({
    ...n,
    dependencies: (n.dependencies || []).filter((d) => keys.has(d)),
  }));
}
export type Slide =
  | { kind: "journey"; title: string }
  | { kind: "region"; title: string; item: components["schemas"]["BodyRegion"] }
  | {
      kind: "text";
      title: string;
      item: components["schemas"]["GroundedText"];
    };
export function dischargeSlides(guide: Guide): Slide[] {
  const slides: Slide[] = [{ kind: "journey", title: "Your visit" }];
  if (guide.summary)
    slides.push({
      kind: "text",
      title: "Your discharge summary",
      item: guide.summary,
    });
  if (guide.care_team_message)
    slides.push({
      kind: "text",
      title: "What your care team told you",
      item: guide.care_team_message,
    });
  if (guide.body_region)
    slides.push({
      kind: "region",
      title: "Where is that?",
      item: guide.body_region,
    });
  for (const item of guide.medications || [])
    slides.push({ kind: "text", title: `Medication · ${item.name}`, item });
  for (const item of guide.home_care || [])
    slides.push({ kind: "text", title: "At home", item });
  for (const item of guide.follow_up || [])
    slides.push({ kind: "text", title: "Your follow-up", item });
  for (const item of guide.warning_signs || [])
    slides.push({ kind: "text", title: "When to get help", item });
  return slides;
}
