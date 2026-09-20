import type { Region } from "./discharge";
// Deterministic broad surface groups on BodyParts3D FJ2810 (meters, Y up).
// +X is anatomical left, confirmed against the upstream left/right humerus/femur bounds.
// These are approximate orientation bands, not organ boundaries or clinical annotations.
export function regionContains(region: Region, x: number, y: number): boolean {
  switch (region) {
    case "head":
      return y >= 1.46;
    case "chest":
      return y >= 1.18 && y < 1.46 && Math.abs(x) < 0.17;
    case "abdomen":
      return y >= 0.98 && y < 1.18 && Math.abs(x) < 0.17;
    case "pelvis":
      return y >= 0.78 && y < 0.98 && Math.abs(x) < 0.18;
    case "left_arm":
      return x >= 0.17 && y >= 0.7 && y < 1.46;
    case "right_arm":
      return x <= -0.17 && y >= 0.7 && y < 1.46;
    case "left_leg":
      return x > 0 && y < 0.78;
    case "right_leg":
      return x <= 0 && y < 0.78;
    case "general":
      return true;
    default:
      return false;
  }
}
