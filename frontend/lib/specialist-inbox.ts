type Interaction = { stage: string; data: Record<string, unknown> };
export function specialistInboxHref(interactions: Interaction[]) {
  const submitted = [...interactions].reverse().find((item) => item.stage === "submitted");
  const receipt = submitted?.data.receipt_id;
  const inbox = process.env.NEXT_PUBLIC_SPECIALIST_INBOX_URL || "/hcp";
  return typeof receipt === "string" && receipt.length > 0
    ? `${inbox}?receipt=${encodeURIComponent(receipt)}`
    : null;
}
